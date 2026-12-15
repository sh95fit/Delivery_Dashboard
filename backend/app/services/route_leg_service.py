"""S3-P2d-2a 실제 경로 구간 누적 (NAVER Directions 5).
- 작업자가 3분마다 계정별로 '마지막 연결 지점 → 새로 완료된 곳'만 계산해 route_legs에 저장
- 저장한 구간은 다시 계산하지 않는다 → 같은 구간 중복 호출 없음, 새 완료가 없으면 호출 0
- ROUTE_LEGS_MODE=live 일 때만 호출 (NAVER_MODE와 별개 — 기존 경로 엔진(Directions 15)은 계속 꺼 둔다)
- 호출 수는 naver_call_log(DB)에 기록 → 재시작·여러 프로세스에도 정확
- 지난 날짜 채우기: python -m app.services.route_leg_service 2026-10-19 2026-10-16"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import requests
from sqlalchemy import text

from app.database import get_dash_engine
from app.services import control_exclude_service, dash_db, day_cache, depart_calc, routes_service
from app.services.day_aggregate import KST, to_kst
from app.services.route_leg_calc import (MEALS, alloc, chunks, control_summary, coord_key, d5_code, delay_min,
                                         dwell_ms, eta_plan, focus_meal, leg_meal, meal_map, meal_progress,
                                         meal_stops, pending_groups, preview_input, split_legs, stop_dwells,
                                         stop_meal, target_at, trim_preview)

logger = logging.getLogger("route_legs")

D5_URL = "https://maps.apigw.ntruss.com/map-direction/v1/driving"
API = "d5"
DAILY_LIMIT = int(os.environ.get("ROUTE_DAILY_LIMIT", "1500"))
MONTHLY_LIMIT = int(os.environ.get("ROUTE_MONTHLY_LIMIT", "55000"))
BACKFILL_RESERVE = 500          # 지난 날짜 채우기는 하루 한도에서 500회를 남기고 멈춤 (당일 경로 우선)
UNREACHABLE = (2, 3, 4, 5)      # 도로와 너무 멂·자동차 길 없음 등 → 그 지점만 '연결 불가'
PREVIEW_RESERVE = 300           # 지도 미리보기는 하루 한도에서 300회를 남기고 막음 (당일 실제 경로 우선)
PREVIEW_TTL = 21600             # 미리보기 결과 보관 6시간 (Redis)
PREVIEW_WORKERS = 4             # 전체 노선 미리보기: 4명씩 동시에 계산
ETA_EVERY = int(os.environ.get("ETA_INTERVAL_MIN", "15")) * 60   # [S3-P2d-4] 남은 경로 자동 재계산 주기(초) — 출발한 노선만
STALL_MIN = int(os.environ.get("ETA_STALL_MIN", "15"))          # [S3-P2d-4b] 정체 = 다음 곳 예상 도착보다 15분 넘게 지났는데 새 완료 없음

_INS = text("""INSERT INTO route_legs (route_date, manager_id, seq, from_lat, from_lng, to_lat, to_lng, to_stop_ids,
        delivered_at, status, error_code, distance_m, duration_ms, fuel_price_naver, toll_fare, ncp_mileage, path, purpose)
    VALUES (:d, :m, :seq, :flat, :flng, :tlat, :tlng, :ids, :at, :status, :code, :dist, :dur, :fuel, :toll, :mil,
        CAST(:path AS jsonb), :purpose)
    ON CONFLICT (route_date, manager_id, seq) DO NOTHING""")


class StopCalls(Exception):
    """호출 꺼짐·한도 도달 → 이번 주기 중단 (다음 주기에 이어서)."""


def enabled() -> bool:
    return os.environ.get("ROUTE_LEGS_MODE", "off").strip() == "live"


def calls_used(d: date) -> tuple[int, int]:
    """(그날 호출 수, 그달 1일~그날 호출 수)"""
    r = dash_db.rows("""SELECT COALESCE(SUM(n) FILTER (WHERE call_date = :d), 0) AS day, COALESCE(SUM(n), 0) AS month
        FROM naver_call_log WHERE api = :api AND call_date >= :m AND call_date <= :d""",
                     {"d": d, "m": d.replace(day=1), "api": API})[0]
    return int(r["day"]), int(r["month"])


def _take_call(purpose: str) -> None:
    today = datetime.now(KST).date()
    day, month = calls_used(today)
    limit = DAILY_LIMIT - {"backfill": BACKFILL_RESERVE, "preview": PREVIEW_RESERVE, "eta": PREVIEW_RESERVE}.get(purpose, 0)
    if day >= limit or month >= MONTHLY_LIMIT:
        raise StopCalls(f"NAVER 호출 한도 도달 (오늘 {day}/{limit}, 이번 달 {month}/{MONTHLY_LIMIT})")
    with get_dash_engine().begin() as c:
        c.execute(text("""INSERT INTO naver_call_log (call_date, api, purpose, n) VALUES (:d, :api, :p, 1)
            ON CONFLICT (call_date, api, purpose) DO UPDATE SET n = naver_call_log.n + 1"""),
                  {"d": today, "api": API, "p": purpose})


def _d5(start: dict, nodes: list[dict], vparams: dict, purpose: str) -> tuple[int, dict | None]:
    """start → nodes(마지막 = 도착, 나머지 = 경유). 반환 (NAVER code, route|None). HTTP 오류는 예외."""
    if not enabled():
        raise StopCalls("ROUTE_LEGS_MODE가 live가 아니라 NAVER를 호출하지 않습니다")
    _take_call(purpose)
    ll = lambda p: f'{p["lng"]},{p["lat"]}'  # noqa: E731
    params = {"start": ll(start), "goal": ll(nodes[-1]), "option": "trafast", **vparams}
    if len(nodes) > 1:
        params["waypoints"] = "|".join(ll(p) for p in nodes[:-1])
    headers = {"x-ncp-apigw-api-key-id": os.environ.get("NAVER_MAPS_API_KEY_ID", ""),
               "x-ncp-apigw-api-key": os.environ.get("NAVER_MAPS_API_KEY", "")}
    r = requests.get(D5_URL, params=params, headers=headers, timeout=15)
    try:
        j = r.json()
    except ValueError:
        j = {}
    j = j if isinstance(j, dict) else {}
    code = d5_code(r.status_code, j)    # 출발=도착(1)·도로와 멂(2) 등은 HTTP 400으로 옴 → 코드로 받아 지점별 처리
    if code is None:
        raise RuntimeError(f"NAVER HTTP {r.status_code}: {r.text[:200]}")
    route = ((j.get("route") or {}).get("trafast") or [None])[0] if code == 0 else None
    return code, route


def _row(d, mid, seq, frm, g, purpose, status="ok", code=None, leg=None, fuel=0, toll=0, mileage=None) -> dict:
    leg = leg or {}
    return {"d": d, "m": mid, "seq": seq, "flat": frm["lat"], "flng": frm["lng"], "tlat": g["lat"], "tlng": g["lng"],
            "ids": g["ids"], "at": g["at"], "status": status, "code": code,
            "dist": int(leg.get("distance_m") or 0), "dur": int(leg.get("duration_ms") or 0),
            "fuel": int(fuel or 0), "toll": int(toll or 0), "mil": mileage,
            "path": json.dumps(leg["path"]) if leg.get("path") else None, "purpose": purpose}


def _save(rows: list[dict]) -> None:
    if rows:
        with get_dash_engine().begin() as c:
            c.execute(_INS, rows)


def _manager_legs(d: date, mid: int, stops: list[dict], origin: dict, vparams: dict, purpose: str,
                  meal: str = "lunch", meal_by_id: dict | None = None) -> dict:
    """[D2-b] stops = 한 식사의 완료 배송지. 같은 식사 구간끼리만 이어 붙임 (석식 첫 구간 = 출발지에서).
    seq는 식사 구분 없이 매니저별로 이어짐 (route_legs 구조 변경 없음)."""
    out = {"calls": 0, "legs": 0, "unreachable": 0}
    done_rows = dash_db.rows("""SELECT seq, to_lat, to_lng, to_stop_ids, status FROM route_legs
        WHERE route_date = :d AND manager_id = :m ORDER BY seq""", {"d": d, "m": mid})
    done = {x for r in done_rows for x in (r["to_stop_ids"] or [])}
    mine = [r for r in done_rows if meal_by_id is None or leg_meal(r["to_stop_ids"], meal_by_id) == meal]
    linked = [r for r in mine if r["status"] != "unreachable"]
    cur = {"lat": float(linked[-1]["to_lat"]), "lng": float(linked[-1]["to_lng"])} if linked else origin
    seq = done_rows[-1]["seq"] if done_rows else 0
    merge, groups = pending_groups(stops, done, coord_key(cur["lat"], cur["lng"]))
    mileage = vparams.get("mileage")

    if merge:     # 마지막 지점과 같은 좌표 → 호출 없이 붙임
        if linked:
            with get_dash_engine().begin() as c:
                c.execute(text("""UPDATE route_legs SET to_stop_ids = to_stop_ids || CAST(:ids AS text[])
                    WHERE route_date = :d AND manager_id = :m AND seq = :s"""),
                          {"ids": merge, "d": d, "m": mid, "s": linked[-1]["seq"]})
        else:
            seq += 1
            _save([_row(d, mid, seq, cur, {**cur, "ids": merge, "at": None}, purpose, status="same")])

    for ch in chunks(groups):
        code, route = _d5(cur, ch, vparams, purpose)
        out["calls"] += 1
        legs = split_legs(route, len(ch))
        if legs:
            s = route.get("summary") or {}
            w = [x["distance_m"] for x in legs]
            fuel, toll = alloc(s.get("fuelPrice"), w), alloc(s.get("tollFare"), w)
            rows, prev = [], cur
            for i, (g, leg) in enumerate(zip(ch, legs)):
                seq += 1
                rows.append(_row(d, mid, seq, prev, g, purpose, leg=leg, fuel=fuel[i], toll=toll[i], mileage=mileage))
                prev = g
            _save(rows)
            out["legs"] += len(rows)
            cur = ch[-1]
            continue
        if code not in (0, 1, *UNREACHABLE):
            logger.warning("route legs %s 계정 %s: NAVER code %s — 다음 주기에 다시", d, mid, code)
            return out
        # 묶음 실패 → 한 지점씩 다시 계산해 문제 지점만 '연결 불가'
        for g in ch:
            if len(ch) == 1:
                c1, r1 = code, route
            else:
                c1, r1 = _d5(cur, [g], vparams, purpose)
                out["calls"] += 1
            l1 = split_legs(r1, 1)
            if l1:
                s = r1.get("summary") or {}
                seq += 1
                _save([_row(d, mid, seq, cur, g, purpose, leg=l1[0], fuel=s.get("fuelPrice"),
                            toll=s.get("tollFare"), mileage=mileage)])
                out["legs"] += 1
                cur = g
            elif c1 == 1:          # 출발 = 도착 (같은 자리)
                seq += 1
                _save([_row(d, mid, seq, cur, g, purpose, status="same", code=1)])
                cur = g
            elif c1 in UNREACHABLE or c1 == 0:
                seq += 1
                _save([_row(d, mid, seq, cur, g, purpose, status="unreachable", code=c1)])
                out["unreachable"] += 1
            else:
                logger.warning("route legs %s 계정 %s: NAVER code %s — 다음 주기에 다시", d, mid, c1)
                return out
    return out


def collect(d: date, purpose: str = "legs") -> dict:
    """그날 완료된 배송지 중 아직 구간에 없는 곳만 이어 붙임. 반환 = 요약.
    [D2-b] 매니저별로 중식·석식을 따로 이어 붙임 (석식 첫 구간은 출발지에서 시작)."""
    out = {"date": d.isoformat(), "managers": 0, "calls": 0, "legs": 0, "unreachable": 0}
    if not enabled():
        out["stopped"] = "ROUTE_LEGS_MODE 꺼짐"
        return out
    all_stops = day_cache.get_day(d).get("stops") or []
    meal_by_id = meal_map(all_stops)
    by: dict[int, list[dict]] = {}
    for s in all_stops:
        if not s.get("has_coord") or s.get("manager_id") is None:
            continue
        at = to_kst(s.get("delivered_at"))
        if at:
            by.setdefault(int(s["manager_id"]), []).append(
                {"id": str(s["delivery_id"]), "lat": float(s["latitude"]), "lng": float(s["longitude"]), "at": at,
                 "meal": stop_meal(s)})
    origin = _origin()
    for mid, stops in sorted(by.items()):
        r = {"calls": 0, "legs": 0, "unreachable": 0}
        try:
            vparams = routes_service._vehicle_params(d, mid)
            for meal in MEALS:
                ms = [x for x in stops if x["meal"] == meal]
                if ms:
                    one = _manager_legs(d, mid, ms, origin, vparams, purpose, meal, meal_by_id)
                    for k in r:
                        r[k] += one[k]
        except StopCalls as e:
            out["stopped"] = str(e)
            for k in r:
                out[k] += r[k]
            break
        except Exception:  # noqa: BLE001
            logger.exception("route legs %s 계정 %s 실패 — 다음 주기에 다시", d, mid)
            continue
        out["managers"] += 1
        for k in r:
            out[k] += r[k]
    return out


# ---------- S3-P2d-2b-1 지도: 실제 경로(실선) 조회 · 남은 경로 미리보기(점선, 버튼으로만 계산) ----------
def _origin() -> dict:
    o, _ = routes_service._active_origin()
    return {"lat": float(o["latitude"]), "lng": float(o["longitude"])}


def _jget(key: str):
    try:
        raw = day_cache._redis().get(key)
        return json.loads(raw) if raw else None
    except Exception:  # noqa: BLE001
        return None


def _jset(key: str, value, ttl: int = PREVIEW_TTL) -> None:
    try:
        day_cache._redis().setex(key, ttl, json.dumps(value, ensure_ascii=False, default=str))
    except Exception:  # noqa: BLE001
        logger.warning("redis set 실패 (미리보기)", exc_info=True)


def _pkey(d: date, mid: int, meal: str = "lunch") -> str:
    return f"route:preview:v2:{d.isoformat()}:{mid}:{meal}"   # [D2-b] 식사별 (v1은 6시간 뒤 자동 삭제)


def _all_key(d: date) -> str:
    return f"route:preview_all:v1:{d.isoformat()}"


def _meal_block(d: date, mid: int, meal: str, ms: list[dict], legs: list[dict], origin: dict, now: datetime,
                skip: set, dwell_min: int | None) -> dict:
    """[D2-b] 한 매니저·한 식사의 남은 경로·관제 (석식 = 출발지에서 시작, 정차 시간도 식사별). NAVER 호출 없음."""
    _, left, sig = preview_input(ms, mid, origin, skip)
    last = _jget(_pkey(d, mid, meal)) if left else None
    rem_ids = [p["id"] for p in left]
    ctl = _control(d, mid, legs, ms, last, rem_ids, now, skip, dwell_min)
    return {"meal": meal, "remaining_stops": len(left), "preview_sig": sig if left else None,
            "preview": trim_preview(last, set(rem_ids)), "control": ctl,
            "preview_stale": bool(last) and ctl["uncalc_n"] > 0}


def legs_view(d: date, dwell_min: int | None = None) -> dict:
    """지도용: 계정별 실제 경로 구간(실선) + 마지막 미리보기(점선, 있을 때만). NAVER 호출 없음.
    [S3-P2d-5c] dwell_min = 화면에서 고른 곳당 정차(분). 없으면 노선별 중앙값.
    [D2-b] meals = 식사별 독립 블록, legs[].meal = 구간 식사. 기존 칸(preview·control 등) = focus_meal 기준 (화면 호환)."""
    rows = dash_db.rows("""SELECT manager_id, seq, status, distance_m, duration_ms, fuel_price_naver, to_stop_ids,
            delivered_at, path, from_lat, from_lng FROM route_legs WHERE route_date = :d ORDER BY manager_id, seq""", {"d": d})
    stops = day_cache.get_day(d).get("stops") or []
    origin = _origin()
    meal_by_id = meal_map(stops)
    firsts: dict = {}     # [P8-0b-3] (계정, 식사) 첫 구간 -> 출발 시각 역산
    for r in rows:
        firsts.setdefault((int(r["manager_id"]), leg_meal(r["to_stop_ids"], meal_by_id)), r)
    mids = {int(r["manager_id"]) for r in rows} | {int(s["manager_id"]) for s in stops if s.get("manager_id") is not None}
    out = {m: {"manager_id": m, "legs": [], "distance_m": 0, "duration_ms": 0, "fuel_price_naver": 0,
               "stops": 0, "unreachable": 0} for m in mids}
    for r in rows:
        m = out[int(r["manager_id"])]
        m["legs"].append({"seq": r["seq"], "status": r["status"], "distance_m": r["distance_m"],
                          "duration_ms": r["duration_ms"], "stop_ids": r["to_stop_ids"] or [],
                          "delivered_at": r["delivered_at"], "path": r["path"] or [],
                          "meal": leg_meal(r["to_stop_ids"], meal_by_id)})
        m["distance_m"] += int(r["distance_m"] or 0)
        m["duration_ms"] += int(r["duration_ms"] or 0)
        m["fuel_price_naver"] += int(r["fuel_price_naver"] or 0)
        m["stops"] += len(r["to_stop_ids"] or [])
        m["unreachable"] += 1 if r["status"] == "unreachable" else 0
    now = datetime.now(KST)
    skip = control_exclude_service.active_ids()     # [S3-P2d-5] 관제 제외 배송지
    by_meal = {meal: meal_stops(stops, meal) for meal in MEALS}
    for mid, m in out.items():
        blocks = []
        for meal in MEALS:
            legs_m = [x for x in m["legs"] if x["meal"] == meal]
            has = bool(legs_m) or any(s.get("manager_id") is not None and int(s["manager_id"]) == mid
                                      for s in by_meal[meal])
            if has:
                blocks.append(_meal_block(d, mid, meal, by_meal[meal], legs_m, origin, now, skip, dwell_min))
        if not blocks:
            blocks.append(_meal_block(d, mid, "lunch", by_meal["lunch"], [], origin, now, skip, dwell_min))
        fm = focus_meal(meal_progress(stops, mid))
        top = next((b for b in blocks if b["meal"] == fm), blocks[0])
        m["meals"] = blocks
        for b in blocks:
            b["depart"] = depart_calc.depart(firsts.get((mid, b["meal"])), origin)
        m["depart"] = depart_calc.earliest([b["depart"] for b in blocks])
        m["focus_meal"] = top["meal"]
        m.update({k: top[k] for k in ("remaining_stops", "preview_sig", "preview", "control", "preview_stale")})
    today = now.date()
    return {"date": d.isoformat(), "origin": origin, "enabled": enabled(), "calls_today": calls_used(today)[0],
            "daily_limit": DAILY_LIMIT, "stall_min": STALL_MIN, "eta_every_min": ETA_EVERY // 60,
            "dwell_manual_min": dwell_min,
            "excludes": control_exclude_service.list_items(),
            "managers": [out[m] for m in sorted(out)]}


def _age_sec(last: dict | None) -> float | None:
    try:
        return (datetime.now(KST) - datetime.fromisoformat(last["calc_at"])).total_seconds()
    except (TypeError, KeyError, ValueError):
        return None


def preview(d: date, mid: int, purpose: str = "preview", every: int | None = None, meal: str | None = None) -> dict:
    """남은 경로: 마지막 완료 지점 → 남은 배송지(배송 순서). 저장하지 않음(물류비 미반영).
    - 버튼(every 없음): 같은 상태(sig)면 다시 호출하지 않음
    - [S3-P2d-4] 자동(every=초): 마지막 계산 후 every초 안이면 상태가 바뀌어도 다시 호출하지 않음
      (그 사이 완료된 곳은 관제 화면에서 빼고 계산)
    - groups = 배송지 묶음별 주행 거리·시간 → 예상 도착·지연 판단에 사용"""
    stops = day_cache.get_day(d).get("stops") or []
    meal = meal if meal in MEALS else focus_meal(meal_progress(stops, mid))   # [D2-b] 식사별 (없으면 지금 보는 식사)
    start, left, sig = preview_input(meal_stops(stops, meal), mid, _origin(), control_exclude_service.active_ids())
    base = {"manager_id": mid, "meal": meal, "sig": sig, "stops": len(left)}
    if not left:
        return {**base, "path": [], "groups": [], "distance_m": 0, "duration_ms": 0, "skipped": 0, "calls": 0,
                "cached": False}
    last = _jget(_pkey(d, mid, meal))
    if last:
        age = _age_sec(last)
        fresh = ("groups" in last and age is not None and age < every) if every else last.get("sig") == sig
        if fresh:
            return {**last, "calls": 0, "cached": True}
    merge, groups = pending_groups([{**p, "at": i} for i, p in enumerate(left)], set(),
                                   coord_key(start["lat"], start["lng"]))
    vparams = routes_service._vehicle_params(d, mid)
    path: list = []
    plan: list[dict] = [{"ids": merge, "distance_m": 0, "duration_ms": 0}] if merge else []
    tot = {"distance_m": 0, "duration_ms": 0, "calls": 0, "skipped": 0}

    def add(route: dict, gs: list[dict]) -> None:
        s = route.get("summary") or {}
        path.extend(route.get("path") or [])
        tot["distance_m"] += int(s.get("distance") or 0)
        tot["duration_ms"] += int(s.get("duration") or 0)
        legs = split_legs(route, len(gs))
        if not legs:        # 구간 나누기 실패 → 묶음 합계를 곳 수대로 나눔 (선은 묶음 마지막 곳에 통째로)
            ones = [1] * len(gs)
            legs = [{"distance_m": a, "duration_ms": b, "path": []}
                    for a, b in zip(alloc(s.get("distance"), ones), alloc(s.get("duration"), ones))]
            legs[-1]["path"] = route.get("path") or []
        for g, leg in zip(gs, legs):
            plan.append({"ids": g["ids"], "distance_m": int(leg["distance_m"]), "duration_ms": int(leg["duration_ms"]),
                         "path": leg.get("path") or []})   # [S3-P2d-5] 묶음별 선 → 완료된 곳 점선은 조회 때 지움

    cur = start
    for ch in chunks(groups):
        code, route = _d5(cur, ch, vparams, purpose)
        tot["calls"] += 1
        if route:
            add(route, ch)
            cur = ch[-1]
            continue
        if code not in (0, 1, *UNREACHABLE):
            raise RuntimeError(f"NAVER code {code}")
        for g in ch:        # 묶음 실패 → 한 곳씩, 문제 지점은 건너뜀
            if len(ch) == 1:
                c1, r1 = code, route
            else:
                c1, r1 = _d5(cur, [g], vparams, purpose)
                tot["calls"] += 1
            if r1:
                add(r1, [g])
                cur = g
            elif c1 == 1:
                plan.append({"ids": g["ids"], "distance_m": 0, "duration_ms": 0})
                cur = g
            else:
                plan.append({"ids": g["ids"], "skipped": True})
                tot["skipped"] += len(g["ids"])
    out = {**base, **tot, "path": path, "groups": plan, "cached": False, "purpose": purpose,
           "calc_at": datetime.now(KST).isoformat()}
    _jset(_pkey(d, mid, meal), out)
    return out


def auto_eta(d: date) -> dict:
    """[S3-P2d-4] 작업자가 배송 시간대에 호출. [D2-b] 식사별 독립 (eta_plan):
    - 출발한 식사에 남은 곳 → ETA_EVERY초마다 다시 계산
    - 석식이 출발하면 그 매니저의 중식 주기 재계산은 멈춤 (남은 중식 = 완료 누락 가능성)
    - 석식 출발 전: 중식 남은 곳 3곳 이하이면 석식 남은 경로 미리 1번 (상태 같으면 다시 호출 안 함)
    - 그 밖의 출발 전 노선은 버튼으로만"""
    out = {"date": d.isoformat(), "managers": 0, "calls": 0, "fresh": 0}
    if not enabled():
        out["stopped"] = "ROUTE_LEGS_MODE 꺼짐"
        return out
    stops = day_cache.get_day(d).get("stops") or []
    mids = sorted({int(s["manager_id"]) for s in stops if s.get("manager_id") is not None})
    for mid in mids:
        for meal, repeat in eta_plan(meal_progress(stops, mid)):
            try:
                r = preview(d, mid, purpose="eta", every=ETA_EVERY if repeat else None, meal=meal)
            except StopCalls as e:
                out["stopped"] = str(e)
                return out
            except Exception:  # noqa: BLE001
                logger.exception("route eta %s 계정 %s %s 실패 — 다음 주기에 다시", d, mid, meal)
                continue
            out["managers"] += 1
            out["calls"] += int(r.get("calls") or 0)
            out["fresh"] += 1 if r.get("cached") else 0
    return out


def _control(d: date, mid: int, legs: list[dict], stops: list[dict], last: dict | None, rem_ids: list[str],
             now: datetime, skip: set | None = None, dwell_min: int | None = None) -> dict:
    """[S3-P2d-4b] 노선 관제: 배송지별 희망 시각 대비 예상 도착(남은 곳)·완료 시각(완료한 곳), 정체·대기 (NAVER 호출 없음)."""
    info: dict = {}
    target_of: dict = {}
    done_stops: list[dict] = []
    excluded: list[dict] = []    
    cancelled: list[dict] = []    
    last_at = None
    for s in stops:
        if s.get("manager_id") is None or int(s["manager_id"]) != mid:
            continue
        sid = str(s.get("delivery_id") or s.get("address_id"))
        aid = int(s["address_id"]) if s.get("address_id") is not None else None
        info[sid] = {"name": s.get("address_name") or sid, "seq": s.get("seq"), "address_id": aid}
        if s.get("cancelled"):            # [S3-P2f] 배송 취소 → 관제에서 빼고 상세에 '배송 취소'로만 표시
            cancelled.append({"id": sid, **info[sid], "target_at": None, "delay_min": None, "done_at": None})
            continue        
        if skip and aid in skip:          # [S3-P2d-5] 관제 제외 → 완료·지연·정체 판단에서 뺌 (지도에는 그대로)
            at_x = to_kst(s.get("delivered_at"))
            excluded.append({"id": sid, **info[sid], "target_at": None, "delay_min": None,
                             "done_at": at_x.isoformat() if at_x else None})
            continue
        tg = target_at(d, s.get("delivery_time"))
        target_of[sid] = tg
        at = to_kst(s.get("delivered_at"))
        if at:
            last_at = at if last_at is None or at > last_at else last_at
            done_stops.append({"id": sid, **info[sid], "target_at": tg.isoformat() if tg else None,
                               "done_at": at.isoformat(), "delay_min": delay_min(at, tg)})
    done_stops.sort(key=lambda x: x["done_at"])
    auto = dwell_ms([(to_kst(x["delivered_at"]), int(x["duration_ms"] or 0)) for x in legs if x.get("delivered_at")])
    dw = int(dwell_min) * 60000 if dwell_min else auto     # [S3-P2d-5c] 화면 옵션으로 고른 값이 있으면 그 값, 없으면 중앙값
    leg_ms: dict = {}
    for x in legs:                                          # 구간 주행 시간은 그 구간 첫 배송지에 (같은 좌표 나머지 곳은 0)
        ids = x.get("stop_ids") or []
        if ids:
            leg_ms[str(ids[0])] = int(x["duration_ms"] or 0)
    done_all = [(str(s.get("delivery_id") or s.get("address_id")), to_kst(s.get("delivered_at"))) for s in stops
                if s.get("manager_id") is not None and int(s["manager_id"]) == mid and s.get("delivered_at")]
    done_all = sorted((x for x in done_all if x[1] is not None), key=lambda x: (x[1], x[0]))   # 관제 제외 곳도 순서에 포함
    dws = stop_dwells(done_all, leg_ms)
    for s in done_stops + excluded:
        v = dws.get(s["id"])
        s["dwell_min"] = round(v / 60000, 1) if v is not None else None
    c = control_summary((last or {}).get("groups") or [], rem_ids, last_at, dw, now, target_of, STALL_MIN,
                        d == now.date())
    for x in c["stops"]:
        x.update(info.get(x["id"], {"name": x["id"], "seq": None}))
    c["no_time"] = [info.get(i, {}).get("name", i) for i in c.pop("no_time_ids")]
    late_done = sum(1 for x in done_stops if (x["delay_min"] or 0) >= 1)
    return {**c, "done": len(done_stops), "late_done": late_done, "done_stops": done_stops, "excluded": excluded,
            "cancelled": cancelled,
            "calc_at": (last or {}).get("calc_at"),
            "dwell_auto_min": round(auto / 60000, 1), "dwell_manual": bool(dwell_min)}


def preview_all_status(d: date) -> dict:
    return _jget(_all_key(d)) or {"status": "idle"}


def start_preview_all(d: date) -> dict:
    """전체 노선 미리보기: 뒤에서 계산(화면은 진행률 조회). 이미 도는 중이면 그 상태를 돌려줌 (10분 넘으면 새로 시작).
    [D2-b] 매니저×식사별로 남은 곳이 있는 노선 모두 (total·done = 노선 수)."""
    st = _jget(_all_key(d))
    now_ts = datetime.now(KST).timestamp()
    if st and st.get("status") == "running" and float(st.get("started_ts") or 0) > now_ts - 600:
        return st
    stops = day_cache.get_day(d).get("stops") or []
    jobs = sorted({(int(s["manager_id"]), stop_meal(s)) for s in stops
                   if s.get("manager_id") is not None and s.get("has_coord") and not s.get("delivered_at")
                   and not s.get("cancelled")}, key=lambda x: (x[0], MEALS.index(x[1])))
    st = {"status": "running", "total": len(jobs), "done": 0, "calls": 0, "failed": [], "started_ts": now_ts}
    _jset(_all_key(d), st)
    threading.Thread(target=_run_all, args=(d, jobs, st), daemon=True).start()
    return st


def _run_all(d: date, jobs: list[tuple[int, str]], st: dict) -> None:
    lock = threading.Lock()

    def one(job: tuple[int, str]) -> None:
        mid, meal = job
        try:
            r, err = preview(d, mid, meal=meal), None
        except Exception as e:  # noqa: BLE001
            r, err = None, str(e)
            if not isinstance(e, StopCalls):
                logger.exception("전체 미리보기 %s 계정 %s %s 실패", d, mid, meal)
        with lock:
            st["done"] += 1
            if r:
                st["calls"] += int(r.get("calls") or 0)
            else:
                st["failed"].append({"manager_id": mid, "meal": meal, "error": err})
            _jset(_all_key(d), st)

    with ThreadPoolExecutor(max_workers=PREVIEW_WORKERS) as ex:
        list(ex.map(one, jobs))
    st["status"] = "done"
    _jset(_all_key(d), st)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for arg in sys.argv[1:]:
        r = collect(date.fromisoformat(arg), purpose="backfill")
        print(r)
        if r.get("stopped"):      # 한도 도달·호출 꺼짐 → 남은 날짜는 다음 실행에서
            break
