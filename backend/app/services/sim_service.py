"""[P9-1] 신규 배송지 시뮬레이션 — DB 읽기(SELECT만) + sim_calc 계산 + NAVER 주소 검색. 저장 없음.

기준 배송지 kind
- all: 최근 28일(어제까지) 운행일 전체 = 배송 가능 배송지 (P9-0c: 11-30~12-27 555곳)
- period: from~to 운행일 (최대 92일, 끝은 어제까지 — 오늘은 배송이 끝나지 않음)
- weekday: from~to 중 고른 요일만 (0=월 … 5=토)
하루 계획 = route_legs(배송 순서·실측 운전 시간·완료 시각) + day_cache.get_day(희망 시각 delivery_time)
- 매번 늦는 배송지(같은 노선 5회 이상 · 절반 이상 늦음)는 희망 시각을 판정에서 뺌 → meta.late_ignored 점검 목록
  (P9-0c 11월: 934 세트4개/추가분, 2279·2261 메종프리베의원 09:30)
- 비용: fact_cost_day(일 비용·유류비·도로 거리) + fact_cost_stop(처리 시간 합) → 분당 배분 비용 · km당 유류비
- 매출: fact_stop_day 순매출(직원식·취소 제외, 저장 스냅샷 — 분석 화면과 수천 원 차이 가능)
결과는 프로세스 메모리 10분 재사용 (route_legs 건수·마지막 id 바뀌면 다시 계산).
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import median

import requests

from app.services import dash_db, day_cache
from app.services import sim_calc as sc
from app.services.day_aggregate import KST, to_kst
from app.services.route_leg_calc import leg_meal, meal_map, stop_id, target_at

ALL_DAYS = 28
MAX_DAYS = 92
MAX_CANDS = 10
LATE_MIN_N = 5
ENDED_DAYS = 7      # [P9-4a] 기간 마지막 7일 배송 없음 = 이용 종료 후보 (12월: 569곳 중 95곳)
# [P9-4a] 담당자 지정 — 희망 시각을 판정에서 뺄 배송지 (노선 무관, 사유 필수)
TARGET_IGNORE = {
    2279: "점심 기준 시각 아님 — 09:30 (담당자 확인 2026-12-31)",   # 메종프리베의원(본원)
    2261: "점심 기준 시각 아님 — 09:30 (담당자 확인 2026-12-31)",   # 메종프리베의원(사무실)
}
CACHE_TTL = 600
CACHE_KEEP = 4
MEALS = ("lunch", "dinner")
HM = re.compile(r"^\d{1,2}:\d{2}$")
GEO_URL = "https://maps.apigw.ntruss.com/map-geocode/v2/geocode"   # P9-0c 확인 (HTTP 200)

SQL_LEGS = """SELECT id, route_date, manager_id, seq, from_lat, from_lng, to_lat, to_lng, to_stop_ids,
  delivered_at, status, distance_m, duration_ms
FROM route_legs WHERE route_date BETWEEN :s AND :e ORDER BY route_date, manager_id, seq"""
SQL_SIG = "SELECT COUNT(*) AS n, MAX(id) AS last FROM route_legs WHERE route_date BETWEEN :s AND :e"
SQL_COST = """SELECT manager_id, COUNT(*) AS days, SUM(cost_total) AS cost,
  SUM(COALESCE(fuel, 0) + COALESCE(fuel_est, 0)) AS fuel, SUM(COALESCE(route_m, 0)) AS route_m
FROM fact_cost_day WHERE work_date BETWEEN :s AND :e AND manager_id IS NOT NULL GROUP BY manager_id"""
SQL_TIME = """SELECT d.manager_id,
  SUM(COALESCE(c.drive_ms, 0) + COALESCE(c.dwell_ms, 0) + COALESCE(c.extra_ms, 0) + COALESCE(c.entry_ms, 0)) AS ms
FROM fact_cost_stop c JOIN fact_cost_day d ON d.work_date = c.work_date AND d.manager_key = c.manager_key
WHERE c.work_date BETWEEN :s AND :e AND d.manager_id IS NOT NULL GROUP BY d.manager_id"""
SQL_REV = """SELECT manager_id, COUNT(DISTINCT work_date) AS days, SUM(net_revenue) AS rev
FROM fact_stop_day WHERE work_date BETWEEN :s AND :e AND manager_id IS NOT NULL
  AND NOT COALESCE(is_internal, false) AND NOT COALESCE(cancelled, false) GROUP BY manager_id"""

# [P9-1b] km당 유류비 분모 — fact_cost_day.route_m이 비면 route_legs 실측 거리 합 (P9-1 확인: 유류 전부 None)
SQL_KM = """SELECT manager_id, SUM(distance_m) AS m FROM route_legs
WHERE route_date BETWEEN :s AND :e AND status = 'ok' AND manager_id IS NOT NULL GROUP BY manager_id"""

# [P9-1c] 기간 유류비 0 (12월 미확정 — P9-1b 확인: 16개 노선 유류 합 0) → 직전 120일 중 유류비·도로 거리 둘 다 있는 날
FUEL_BACK_DAYS = 120

_cache: dict = {}
_lock = threading.Lock()


def _today():
    return datetime.now(KST).date()


def _meal(m):
    m = (m or "lunch").strip()
    if m not in MEALS:
        raise ValueError("식사는 lunch·dinner 중 하나입니다")
    return m


def _wds(v):
    if v is None or v == "":
        return []
    items = v.split(",") if isinstance(v, str) else list(v)
    out = sorted({int(x) for x in items if str(x).strip() != ""})
    if any(x < 0 or x > 6 for x in out):
        raise ValueError("요일은 0(월)~6(일)입니다")
    return out


def _range(kind, s, e, wds_raw):
    if kind not in ("all", "period", "weekday"):
        raise ValueError("기준은 all·period·weekday 중 하나입니다")
    last = _today() - timedelta(days=1)
    if kind == "all":
        s, e = last - timedelta(days=ALL_DAYS - 1), last
    if s is None or e is None:
        raise ValueError("기간(from·to)을 넣으세요")
    if e > last:
        raise ValueError(f"기간 끝은 어제({last})까지입니다 — 오늘은 배송이 끝나지 않았습니다")
    if s > e:
        raise ValueError("기간 시작이 끝보다 늦습니다")
    if (e - s).days + 1 > MAX_DAYS:
        raise ValueError(f"기간은 최대 {MAX_DAYS}일입니다")
    wds = _wds(wds_raw)
    if kind == "weekday" and not wds:
        raise ValueError("요일을 하나 이상 고르세요 (0=월 … 5=토)")
    return s, e, (wds if kind == "weekday" else [])


def _ids(v):
    if v is None:
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            v = [x for x in v.strip("{}").split(",") if x]
    if not isinstance(v, (list, tuple)):
        v = [v]
    return [str(x).strip().strip('"') for x in v]


def _mins(t) -> float:
    return t.hour * 60 + t.minute + t.second / 60


def _build(s, e, wds, meal):
    by_day = defaultdict(lambda: defaultdict(list))
    for r in dash_db.rows(SQL_LEGS, {"s": s, "e": e}):
        d = r["route_date"]
        if r["manager_id"] is None or (wds and d.weekday() not in wds):
            continue
        by_day[d][int(r["manager_id"])].append(r)
    names, aname, obs, raw, origins = {}, {}, defaultdict(list), [], Counter()
    last = {}   # [P9-4a] 배송지별 마지막 배송일
    for d in sorted(by_day):
        stops = day_cache.get_day(d).get("stops") or []
        by = {stop_id(x): x for x in stops}
        mm = meal_map(stops)
        for x in stops:
            if x.get("manager_id") is not None and x.get("manager_name"):
                names[int(x["manager_id"])] = x["manager_name"]
        for mid, ls in by_day[d].items():
            ls = [l for l in ls if leg_meal(_ids(l["to_stop_ids"]), mm) == meal]
            if not ls or ls[0]["from_lat"] is None:
                continue
            origin = (float(ls[0]["from_lat"]), float(ls[0]["from_lng"]))
            origins[(round(origin[0], 5), round(origin[1], 5))] += 1
            rs = []
            for l in ls:
                at = to_kst(l["delivered_at"])
                if at is None or l["to_lat"] is None or l["from_lat"] is None:
                    continue
                lat, lng = float(l["to_lat"]), float(l["to_lng"])
                sm = sc.straight_m(l["from_lat"], l["from_lng"], lat, lng)
                dur, dist = int(l["duration_ms"] or 0), int(l["distance_m"] or 0)
                if l["status"] == "ok" and dur > 0:
                    lm, lk = dur / 60000, dist / 1000
                elif l["status"] == "same":
                    lm, lk = 0.0, 0.0
                else:
                    lm, lk = sc.drive_min(sm), sc.road_km(sm)
                done = _mins(at)
                aids, tg, nm = [], {}, None
                for i in _ids(l["to_stop_ids"]):
                    x = by.get(i)
                    if not x or x.get("cancelled") or x.get("address_id") is None:
                        continue
                    aid = int(x["address_id"])
                    aids.append(aid)
                    nm = nm or x.get("address_name")
                    aname[aid] = x.get("address_name")
                    last[aid] = d
                    t = target_at(d, x.get("delivery_time"))
                    if t is not None:
                        tm = _mins(t)
                        tg[aid] = tm
                        if aid not in TARGET_IGNORE:
                            obs[aid].append((tm - done, tm, mid))   # [P9-4a] 배송지 단위
                rs.append({"aids": aids, "tg": tg, "name": nm, "lat": lat, "lng": lng, "done": done,
                           "leg_min": lm, "leg_km": lk})
            if rs:
                raw.append((d, mid, origin, rs))
    late = {}
    for aid, v in obs.items():   # [P9-4a] 배송지 단위 — P9-4-2: 노선 단위라 메종프리베가 다른 노선 날엔 남았음
        n_late = sum(1 for sl, _, _ in v if sc._late(sl))   # [P9-1g] 1분 이상 늦음
        if len(v) >= LATE_MIN_N and n_late * 2 >= len(v):
            mids = Counter(m for _, _, m in v)
            late[aid] = {"mid": mids.most_common(1)[0][0], "mids": sorted(mids), "aid": aid, "name": aname.get(aid),
                         "n": len(v), "late": n_late, "target": sc.min_to_hm(median(t for _, t, _ in v)),
                         "slack_med": round(median(sl for sl, _, _ in v), 1)}
    plans = defaultdict(list)
    for d, mid, origin, rs in raw:
        st = []
        for x in rs:
            ts = [t for a, t in x["tg"].items() if a not in TARGET_IGNORE]
            st.append({"id": x["aids"][0] if x["aids"] else None, "aids": x["aids"], "name": x["name"],
                       "lat": x["lat"], "lng": x["lng"], "done": x["done"], "target": min(ts) if ts else None,
                       "tg": x["tg"], "leg_min": x["leg_min"], "leg_km": x["leg_km"], "new": False})
        plans[mid].append({"key": f"{d}:{mid}", "day": d.isoformat(), "wd": d.weekday(), "mid": mid,
                           "origin": origin, "stops": st})
    cut_d = e - timedelta(days=ENDED_DAYS - 1)
    return {"plans": dict(plans), "names": names,
            "late": sorted(late.values(), key=lambda x: (x["mid"], x["slack_med"])), "late_aids": set(late),
            "ended": {a: d for a, d in last.items() if d < cut_d}, "anames": aname,
            "target_ignored": [{"aid": a, "name": aname.get(a), "why": w} for a, w in TARGET_IGNORE.items() if a in aname],
            "days": sorted({d.isoformat() for d, *_ in raw}),
            "origin": list(origins.most_common(1)[0][0]) if origins else None, "_views": {}}

SQL_FUEL_MONTH = """SELECT manager_id, to_char(work_date, 'YYYY-MM') AS ym,
  SUM(COALESCE(fuel, 0) + COALESCE(fuel_est, 0)) AS fuel, SUM(COALESCE(ncp_fuel, 0)) AS ncp,
  SUM(COALESCE(route_m, 0)) AS route_m
FROM fact_cost_day WHERE work_date BETWEEN :s AND :e AND manager_id IS NOT NULL GROUP BY manager_id, ym"""


def _fuel_rates(s, e):
    """[P9-1f] km당 유류비 = 실제 유류비 월 합 ÷ 같은 달 도로 거리 (유류비 기록 있는 달만, 직전 120일이 걸친 달부터).
    P9-1e 진단 정정: 실제 ÷ NAVER 추정 = 1.26~2.72배 (9~11월, 출퇴근·복귀 등 배송 구간 밖 주행 포함) → NAVER만 쓰면 약 절반 과소.
    실제 기록 없는 노선 = NAVER 추정 km당 × 기록 노선들의 보정 배수 중앙 (참고값).
    반환 {mid: (km당 원, 출처, NAVER 추정 km당)}."""
    s0 = (s - timedelta(days=FUEL_BACK_DAYS)).replace(day=1)
    by = defaultdict(lambda: {"fuel": 0.0, "ncp_f": 0.0, "m_f": 0.0, "ncp": 0.0, "m": 0.0, "yms": []})
    for r in dash_db.rows(SQL_FUEL_MONTH, {"s": s0, "e": e}):
        v = by[int(r["manager_id"])]
        f, n, m = float(r["fuel"] or 0), float(r["ncp"] or 0), float(r["route_m"] or 0)
        if m <= 0:
            continue
        if n > 0:
            v["ncp"] += n
            v["m"] += m
        if f > 0:
            v["fuel"] += f
            v["ncp_f"] += n
            v["m_f"] += m
            v["yms"].append(r["ym"])
    ratios = [v["fuel"] / v["ncp_f"] for v in by.values() if v["fuel"] > 0 and v["ncp_f"] > 0]
    k = median(ratios) if ratios else None
    out = {}
    for mid, v in by.items():
        ncp_km = v["ncp"] / (v["m"] / 1000) if v["m"] > 0 and v["ncp"] > 0 else None
        if v["fuel"] > 0 and v["m_f"] > 0:
            yms = sorted(v["yms"])
            out[mid] = (v["fuel"] / (v["m_f"] / 1000), f"실제 유류비 {yms[0]}~{yms[-1]} ({len(yms)}개월)", ncp_km)
        elif ncp_km is not None and k:
            out[mid] = (ncp_km * k, f"NAVER 추정 × 보정 {k:.2f} (실제 기록 없음 · 참고)", ncp_km)
        elif ncp_km is not None:
            out[mid] = (ncp_km, "NAVER 추정 (보정 없음 · 참고)", ncp_km)
    return out


def _costs(s, e):
    cost = {int(r["manager_id"]): dict(r) for r in dash_db.rows(SQL_COST, {"s": s, "e": e})}
    tms = {int(r["manager_id"]): float(r["ms"] or 0) for r in dash_db.rows(SQL_TIME, {"s": s, "e": e})}
    kms = {int(r["manager_id"]): float(r["m"] or 0) for r in dash_db.rows(SQL_KM, {"s": s, "e": e})}
    fr = _fuel_rates(s, e)   # [P9-1f]
    rev = {int(r["manager_id"]): dict(r) for r in dash_db.rows(SQL_REV, {"s": s, "e": e})}
    out = {}
    for mid in set(cost) | set(rev):
        c, r = cost.get(mid) or {}, rev.get(mid) or {}
        days, ct = int(c.get("days") or 0), float(c.get("cost") or 0)
        fu, rm = float(c.get("fuel") or 0), float(c.get("route_m") or 0) or kms.get(mid, 0.0)
        rd, rv = int(r.get("days") or 0), float(r.get("rev") or 0)
        ms = tms.get(mid, 0.0)
        fpk, fsrc, fncp = fr.get(mid, (None, None, None))
        out[mid] = {"cost_day": ct / days if days and ct > 0 else None, "rev_day": rv / rd if rd else None,
                    "cost_per_min": ct / (ms / 60000) if ms > 0 and ct > 0 else None,   # [P9-1c] 0원 = 미확정
                    "fuel_per_km": fpk, "fuel_src": fsrc, "fuel_ncp_per_km": fncp, "cost_days": days,
                    "km_src": "cost_day" if c.get("route_m") else ("legs" if kms.get(mid) else None)}
    # [P9-1d] km당 유류비 없는 노선(직전 120일 기록 없음 — 자차·전기차 등 추정) = 확정 노선들의 중앙값
    known = [v["fuel_per_km"] for v in out.values() if v["fuel_per_km"]]
    if known:
        fm = median(known)
        for v in out.values():
            if v["fuel_per_km"] is None and v["cost_day"] is not None:
                v["fuel_per_km"], v["fuel_src"] = fm, "다른 노선 중앙값"
    return out


def _plans(kind, s, e, wds, meal):
    sig = dict(dash_db.rows(SQL_SIG, {"s": s, "e": e})[0])
    key = (kind, s, e, tuple(wds), meal, int(sig["n"] or 0), sig["last"])
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL:
            return hit[1]
    t0 = time.time()
    data = _build(s, e, wds, meal)
    data["costs"] = _costs(s, e)
    data["build_s"] = round(time.time() - t0, 2)
    with _lock:
        _cache[key] = (now, data)
        for k in sorted(_cache, key=lambda k: _cache[k][0])[:-CACHE_KEEP]:
            _cache.pop(k, None)
    return data


# ---------- [P9-4a] 판정 보기 — 날 분류 · 희망 시각 제외 · 이용 종료 (SIMULATION_RULES.md 14장) ----------
OPT_DEFAULT = {"regroup": True, "drop_late": True, "drop_ended": False}


def _opts(src) -> dict:
    o = dict(OPT_DEFAULT)
    for k in o:
        v = (src or {}).get(k)
        if v is not None:
            o[k] = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
    return o


def _cond(src) -> dict:
    c = {"min_ok": None, "max_add": None}
    mo, ma = (src or {}).get("min_ok"), (src or {}).get("max_add")
    if mo not in (None, ""):
        mo = float(mo)
        if not 0 <= mo <= 1:
            raise ValueError("지킨 날 조건은 0~1 사이입니다")
        c["min_ok"] = mo
    if ma not in (None, ""):
        ma = float(ma)
        if not 0 < ma <= 180:
            raise ValueError("최대 추가 시간은 1~180분입니다")
        c["max_add"] = ma
    return c


def _trim(p, drop_t, ended):
    st = []
    for s in p["stops"]:
        if drop_t and drop_t & set(s.get("aids") or ()):
            ts = [t for a, t in (s.get("tg") or {}).items() if a not in drop_t and a not in TARGET_IGNORE]
            s = dict(s, target=min(ts) if ts else None)
        st.append(s)
    q = {**p, "stops": st}
    if ended:
        for s in st:
            aids = s.get("aids") or []
            if aids and all(a in ended for a in aids):
                q, _ = sc.remove_stop(q, sc._skey(s))
    return q


def _view(data, opts):
    key = (opts["regroup"], opts["drop_late"], opts["drop_ended"])
    with _lock:
        hit = data["_views"].get(key)
    if hit is not None:
        return hit
    raw = data["plans"]
    cls = sc.classify_days(raw)
    plans = sc.regroup(raw, cls) if opts["regroup"] else raw
    drop_t = data["late_aids"] if opts["drop_late"] else set()
    ended = set(data["ended"]) if opts["drop_ended"] else set()
    if drop_t or ended:
        plans = {m: [q for q in (_trim(p, drop_t, ended) for p in ps) if q["stops"]] for m, ps in plans.items()}
        plans = {m: ps for m, ps in plans.items() if ps}
    summ: dict = {}
    for mid, ps in raw.items():
        for p in ps:
            kd, dom, _ = cls[p["key"]]
            v = summ.setdefault(mid, {"own": 0, "cover_out": 0, "mixed": 0, "cover_in": 0})
            v[{"own": "own", "cover": "cover_out", "mixed": "mixed"}[kd]] += 1
            if kd == "cover":
                summ.setdefault(dom, {"own": 0, "cover_out": 0, "mixed": 0, "cover_in": 0})["cover_in"] += 1
    out = {"plans": plans, "day_class": summ}
    with _lock:
        data["_views"][key] = out
    return out


def _meta_extra(data, view, opts, cond=None):
    nm = data["names"]
    return {"opts": opts, "cond": cond, "target_ignored": data["target_ignored"],
            "ended": [{"aid": a, "name": data["anames"].get(a), "last": d.isoformat()}
                      for a, d in sorted(data["ended"].items(), key=lambda x: x[1])],
            "day_class": [{"mid": m, "name": nm.get(m, str(m)), **v} for m, v in sorted(view["day_class"].items())]}


def _r(v, n=1):
    return None if v is None else round(float(v), n)


def _route_extra(plans):
    """[P9-4b-1] 기준 정보 — 출발 중앙·p90(추정), 하루 도로 km 중앙, 대신 운행 편입 일수."""
    deps = [p["stops"][0]["done"] - (p["stops"][0].get("leg_min") or 0.0) - sc.DWELL_MIN for p in plans if p["stops"]]
    kms = [sum(s.get("leg_km") or 0.0 for s in p["stops"]) for p in plans if p["stops"]]
    return {"dep_med": sc.min_to_hm(median(deps)) if deps else None,
            "dep_p90": sc.min_to_hm(sc._q(deps, .9)) if deps else None,
            "km_day": _r(median(kms)) if kms else None,
            "cover_days": sum(1 for p in plans if p.get("cover_by") is not None)}


def _pt_out(v):
    """[P9-4b-1] 지도 점 — 평소 순서 · 희망 시각 · 여유 중앙 · 늦은 횟수 · 마지막 배송일."""
    sl, seq, tg = v.pop("_sl"), v.pop("_seq"), v.pop("_tg")
    v["seq_med"] = int(round(median(seq))) if seq else None
    v["slack_med"] = _r(median(sl)) if sl else None
    v["late_n"] = sum(1 for x in sl if sc._late(x))
    v["target"] = sc.min_to_hm(median(tg)) if tg else None
    v["seen"] = v.pop("_seen")
    return v


def _route_summary(mid, plans, costs, names, n_days):
    finish = [p["stops"][-1]["done"] for p in plans if p["stops"]]
    mins = [x for x in (sc.day_min_slack(p) for p in plans) if x is not None]
    c = costs.get(mid) or {}
    cd, rd = c.get("cost_day"), c.get("rev_day")
    return {"mid": mid, "name": names.get(mid, str(mid)), "route_days": len(plans),
            "few": len(plans) < sc.FEW_SHARE * n_days,
            "stops_med": _r(median(len(p["stops"]) for p in plans), 0) if plans else None,
            "finish_med": sc.min_to_hm(median(finish)) if finish else None,
            "slack_med": _r(median(mins)) if mins else None, "slack_p10": _r(sc._q(mins, .1)),
            "cost_day": _r(cd, 0), "rev_day": _r(rd, 0),
            "ratio": _r(cd / rd * 100, 2) if cd and rd else None,
            "cost_per_min": _r(c.get("cost_per_min"), 0), "fuel_per_km": _r(c.get("fuel_per_km"), 0),
            **_route_extra(plans)}


def base(kind="all", s=None, e=None, weekdays=None, meal="lunch", opts=None):
    meal = _meal(meal)
    s, e, wds = _range(kind, s, e, weekdays)
    data = _plans(kind, s, e, wds, meal)
    opts = _opts(opts)   # [P9-4a]
    view = _view(data, opts)
    P = view["plans"]
    n_days = len(data["days"])
    routes = [_route_summary(m, ps, data["costs"], data["names"], n_days) for m, ps in P.items()]
    sup = sc.support_mids(P)
    for r in routes:
        r["support"] = r["mid"] in sup
        r["day_class"] = view["day_class"].get(r["mid"])
    routes.sort(key=lambda r: (r["few"] or r["support"], -r["route_days"], r["mid"]))
    ended = data["ended"]
    main = sc.main_owner(data["plans"])   # [P9-4a-2] 점 = 주 담당 여부 (화면 주변 집계는 자기 배송지만)
    shown = _view(data, dict(opts, drop_ended=False))["plans"]   # 지도 = 종료 후보도 보냄 (화면 토글)
    pts = {}
    for mid, ps in shown.items():
        for p in ps:
            for i, st in enumerate(p["stops"]):
                k = (round(st["lat"], 5), round(st["lng"], 5), mid)
                v = pts.setdefault(k, {"lat": k[0], "lng": k[1], "mid": mid, "name": st.get("name"), "n": 0,
                                       "ended": False, "last": None, "own": False,
                                       "aid": None, "_sl": [], "_seq": [], "_tg": [], "_seen": None})
                v["n"] += 1
                v["_seq"].append(i + 1)   # [P9-4b-1]
                v["_seen"] = max(v["_seen"] or p["day"], p["day"])
                if v["aid"] is None and st.get("aids"):
                    v["aid"] = st["aids"][0]
                _sl = sc._slack(st)
                if _sl is not None:
                    v["_sl"].append(_sl)
                    v["_tg"].append(st["target"])
                aids = st.get("aids") or []
                if any(mid in (main.get(a) or ()) for a in aids):
                    v["own"] = True
                if aids and all(a in ended for a in aids):
                    v["ended"], v["last"] = True, max(ended[a] for a in aids).isoformat()
    return {"meta": {"kind": kind, "from": s.isoformat(), "to": e.isoformat(), "weekdays": wds, "meal": meal,
                     "days": n_days, "build_s": data["build_s"], "origin": data["origin"],
                     "late_ignored": data["late"], **_meta_extra(data, view, opts),
                     "model": {"short_m": sc.SHORT_M, "fit": [sc.FIT_A, sc.FIT_B], "dwell": sc.DWELL_MIN,
                               "safe_min": sc.SAFE_MIN, "err_p75": sc.ERR_P75, "ok_share": sc.OK_SHARE}},
            "routes": routes, "points": [_pt_out(v) for v in pts.values()]}

def _cand(c, i):
    try:
        lat, lng = float(c["lat"]), float(c["lng"])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"{i + 1}번째 신규 배송지 좌표가 없습니다")
    if not (33 < lat < 39 and 124 < lng < 132):
        raise ValueError(f"{i + 1}번째 신규 배송지 좌표가 국내 범위 밖입니다")
    t = c.get("target")
    if t not in (None, "") and not HM.match(str(t)):
        raise ValueError(f"{i + 1}번째 희망 시각은 HH:MM 형식입니다")
    dw = c.get("dwell")
    return {"id": str(c.get("id") or f"n{i + 1}"), "name": (c.get("name") or f"신규 {i + 1}")[:60],
            "lat": lat, "lng": lng, "target": sc.hm_to_min(t) if t else None,
            "dwell": None if dw in (None, "") else max(0.0, min(float(dw), 60.0)),
            "daily_revenue": max(0.0, float(c.get("daily_revenue") or 0)), "weekdays": _wds(c.get("weekdays"))}


ROW_KEYS = ("mid", "name", "route_days", "few", "support", "far", "n", "ok", "safe", "fail", "eligible", "score", "ranks",
            "near_n", "near_v", "near_basis", "near_name", "far_m", "far_min", "fail_new", "fail_down", "blockers", "cond_ok", "same_addr", "real")   # [P9-1g] 실패 원인
ROUND1 = ("ok_share", "safe_share", "delta_med", "delta_lo", "delta_hi", "delta_p25", "delta_p75",
          "after_med", "late_med")


def _row_out(r):
    o = {k: r.get(k) for k in ROW_KEYS}
    for k in ROUND1:
        o[k] = _r(r.get(k), 3 if k.endswith("share") else 1)
    o["dkm_med"] = _r(r.get("dkm_med"), 2)
    o["near_m"] = _r(r.get("near_m"), 0)
    o["add_cost"], o["add_fuel"] = _r(r.get("add_cost"), 0), _r(r.get("add_fuel"), 0)
    for k in ("ratio_before", "ratio_after", "d_ratio", "new_ratio", "d_total"):
        o[k] = _r(r[k] * 100, 3 if k == "d_total" else 2) if r.get(k) is not None else None
    smp = dict(r["sample"])
    for k in ("delta", "new_slack"):
        smp[k] = _r(smp.get(k))
    o["sample"] = smp
    o["days"] = r.get("days")   # [P9-4b-1]
    return o


def _adj_out(a, names):
    """[P9-1h] 조정안 반올림 · 받는 노선 이름."""
    for it in a.get("items") or []:
        for d in [it["new"], it["base"]] + it["recv"]:
            for k in ("ok_share", "safe_share"):
                if k in d:
                    d[k] = _r(d[k], 3)
            d["delta_med"] = _r(d.get("delta_med"))
        it["safe_min"], it["net_min"], it["add_cost"] = _r(it["safe_min"], 3), _r(it["net_min"]), _r(it["add_cost"], 0)
    for b in a.get("blockers") or []:
        b["recv_name"] = names.get(b["recv"]) if b.get("recv") is not None else None
    return a


# ---------- [P9-4c] 실제 경로(NAVER) 반영 순위 (SIMULATION_RULES.md 17장) ----------
#   트리마제 12-31: 윤재원 추정 +7.6분 -> NAVER +19.3분 (출발지 -> 강 건너 첫 배송지) — 직선 추정이 다리·진입로 우회를 못 봄
REAL_CANDS = 3   # 신규 3곳 이하만 (호출 보호)
REAL_TOP = 3     # 처음 확인 = 추천 + 순위 상위 3
REAL_MAX = 6     # 새 1위 미확인이면 추가 확인 · 노선 최대 6 (주소당 호출 최대 12)


def _real_diff(plans, c, cnt):
    """노선 대표 날(추가 시간 중앙) 1일을 NAVER로 -> 실제 추가 - 추정 추가 (분, None = 확인 불가)."""
    vps = sc.verify_days(plans, c, n=1)
    if not vps:
        return None
    vp = vps[0]
    res, _ = _d5_legs(vp["prev"], c, vp["next"], cnt)
    if not res["legs"]:
        return None
    g = res["legs"]
    f = None
    if vp["next"] is not None and len(g) > 1:
        bres, _ = _d5_legs(vp["prev"], vp["next"], None, cnt)
        if bres["legs"] and bres["legs"][0]["min"] >= sc.TF_MIN_BASE:
            f = sc.time_factor(vp["next"]["leg_min"], bres["legs"][0]["min"])
    plan = next(p for p in plans if p["key"] == vp["key"])
    ev = sc.verify_eval(plan, c, vp, g[0]["min"], g[1]["min"] if len(g) > 1 else None,
                        g[0]["km"], g[1]["km"] if len(g) > 1 else None, f=f or 1.0)
    return ev["delta"] - vp["est_delta"]


def _real_rank(P, c, rows, rec, data, n_days, sup, cond, info):
    """상위 노선 보정(실제 - 추정)을 그 노선 모든 날 추가 시간에 더해 다시 순위. 한도·오류 = 그때까지 결과만 + 안내."""
    corr: dict = {}
    rank = sorted(rows, key=lambda r: (not r.get("eligible"), r.get("score", 999), r["mid"]))
    want = [rec.get("overall") or rec.get("fallback")] + [r["mid"] for r in rank[:REAL_TOP]]
    stop = False
    for _ in range(REAL_MAX):
        todo = [m for m in dict.fromkeys(want) if m is not None and m not in corr]
        if not todo or stop:
            break
        for m in todo:
            if len(corr) >= REAL_MAX:
                stop = True
                break
            cnt = [0]
            d = None
            try:
                d = _real_diff(P.get(m) or [], c, cnt)
            except Exception as err:   # 한도·NAVER 오류 -> 직선 추정 유지
                info["note"] = f"실제 경로 확인 일부만 반영 — {err}"
                stop = True
            info["calls"] += cnt[0]
            if stop:
                break
            corr[m] = None if d is None else round(d, 1)
        got = {m: v for m, v in corr.items() if v is not None}
        rows = sc.route_rows(P, c, data["costs"], data["names"], n_days, sup, got)
        rec = sc.recommend(rows, cond)
        want = [rec.get("overall") or rec.get("fallback")]
    info["checked"] += len(corr)
    return rows, rec, {m: v for m, v in corr.items() if v is not None}


def evaluate(body: dict):
    meal = _meal(body.get("meal"))
    kind = body.get("kind") or "all"
    def _d(v):
        return datetime.strptime(v, "%Y-%m-%d").date() if v else None
    s, e, wds = _range(kind, _d(body.get("from")), _d(body.get("to")), body.get("weekdays"))
    raw = body.get("cands") or []
    if not raw:
        raise ValueError("신규 배송지를 하나 이상 넣으세요")
    if len(raw) > MAX_CANDS:
        raise ValueError(f"신규 배송지는 최대 {MAX_CANDS}곳입니다")
    cands = [_cand(c, i) for i, c in enumerate(raw)]
    t0 = time.time()
    data = _plans(kind, s, e, wds, meal)
    opts, cond = _opts(body), _cond(body)   # [P9-4a]
    view = _view(data, opts)
    P = view["plans"]
    n_days = len(data["days"])
    sup = sc.support_mids(P)   # [P9-1c] 대신 노선 1회 계산
    use_real = bool(body.get("real")) and len(cands) <= REAL_CANDS   # [P9-4c]
    rinfo = {"on": use_real, "calls": 0, "checked": 0, "note": None}
    if body.get("real") and not use_real:
        rinfo["note"] = f"신규 {len(cands)}곳 — 실제 경로 반영은 {REAL_CANDS}곳 이하만 (직선 추정 판정)"
    out = []
    for c in cands:
        rows = sc.route_rows(P, c, data["costs"], data["names"], n_days, sup)
        rec = sc.recommend(rows, cond)
        corr = {}
        if use_real:   # [P9-4c] 실제 경로(NAVER) 보정 -> 다시 순위
            rows, rec, corr = _real_rank(P, c, rows, rec, data, n_days, sup, cond, rinfo)
        rows.sort(key=lambda r: (not r.get("eligible"), r.get("score", 999), r["mid"]))
        sens = None
        if c["target"] is None:   # [P9-1g] 희망 시각 미입력 → 시각별 가능 여부 (추천·조건부 + 기준별 1순위, 최대 3노선)
            ms = [rec["overall"] or rec.get("fallback")] + [x["first"] for x in rec["criteria"]]
            ms = list(dict.fromkeys(m for m in ms if m is not None))[:3]
            sens = sc.target_sens(P, c, ms)
            for x in sens:
                x["name"] = data["names"].get(x["mid"], str(x["mid"]))
                for b in x["by"]:
                    b["ok_share"], b["safe_share"] = _r(b["ok_share"], 3), _r(b["safe_share"], 3)
        warn = None
        if sens and rec["overall"] is not None:   # [P9-1h] 시각 미입력 추천이 특정 시각엔 지킨 날 80% 미만
            w = next((x for x in sens if x["mid"] == rec["overall"]), None)
            warn = [b["target"] for b in (w["by"] if w else [])
                    if b["ok_share"] is not None and b["ok_share"] < sc.OK_SHARE] or None
        cx = dict(c, extra=corr.get(rec["overall"] or rec.get("fallback")) or 0.0) if corr else c   # [P9-4c]
        adj = _adj_out(sc.adjust(P, cx, rows, rec, data["costs"], data["names"], n_days, sup),
                       data["names"])   # [P9-1h] tight·conditional만 계산
        alt = None if rec.get("same_addr") else _near_alt(rec, rows)   # [P9-3c] · [P9-4b-2] 동일 주소면 생략 가까운 노선이 기준 미달 → 그 노선 조정안
        if alt is not None and not adj["items"]:
            a2 = _adj_out(sc.adjust(P, c, rows, {"status": "conditional", "overall": None, "fallback": alt["mid"]},
                                    data["costs"], data["names"], n_days, sup), data["names"])
            if a2["items"]:
                a2["alt_near"] = alt["mid"]
                a2["note"] = (f"가까운 노선 {alt['name']}(지킨 날 {alt['ok_share']:.0%})은 기준 미달 — 아래처럼 조정하면 "
                              f"{alt['name']}로 배치 가능 (추천 {data['names'].get(rec['overall'], rec['overall'])}보다 추가 {alt['gap']:.1f}분 적음)")
                adj = a2
        out.append({"id": c["id"], "name": c["name"], "lat": c["lat"], "lng": c["lng"],
                    "target": sc.min_to_hm(c["target"]), "weekdays": c["weekdays"],
                    "criteria": rec["criteria"], "overall": rec["overall"], "reason": rec["reason"],
                    "fallback": rec.get("fallback"),   # [P9-1e] 조건부 후보
                    "status": rec["status"], "sens": sens,   # [P9-1g]
                    "same_addr": rec.get("same_addr") or [],   # [P9-4b-2]
                    "sens_warn": warn, "adjust": adj,   # [P9-1h]
                    "rows": [_row_out(r) for r in rows]})
    steps = None
    if len(cands) > 1:
        steps = sc.assign_all(P, cands, data["costs"], data["names"], n_days, cond=cond)["steps"]
        for st in steps:
            st["delta_med"] = _r(st.get("delta_med"))
            st["ok_share"] = _r(st.get("ok_share"), 3)
            st["regret"] = _r(st.get("regret"))
            solo = next((o for o in out if o["id"] == st["id"]), None)   # [P9-1f] 개별 추천과 비교
            st["solo"] = (solo["overall"] or solo.get("fallback")) if solo else None   # [P9-1g] 추천 없으면 조건부 후보
            st["solo_status"] = solo["status"] if solo else None
            st["changed"] = st["solo"] is not None and st["solo"] != st["mid"]
            for t in st.get("top") or []:
                for k2 in ("ok_share", "safe_share"):
                    t[k2] = _r(t.get(k2), 3)
                t["delta_med"], t["after_med"] = _r(t.get("delta_med")), _r(t.get("after_med"))
    return {"meta": {"kind": kind, "from": s.isoformat(), "to": e.isoformat(), "weekdays": wds, "meal": meal,
                     "days": n_days, "build_s": data["build_s"], "calc_s": round(time.time() - t0, 2),
                     "late_ignored": data["late"], "origin": data["origin"], "real": rinfo, **_meta_extra(data, view, opts, cond)},
            "results": out, "combined": steps}


NEAR_ALT_OK = 0.6    # [P9-3c] 가까운 노선 조정안 = 지킨 날 60% 이상
NEAR_ALT_GAP = 5.0   # 추천보다 추가 5분 이상 적을 때


def _near_alt(rec, rows):
    """[P9-3c] 추천이 가까운 노선이 아님 · 가까운 노선 = 지킨 날 60% 이상 · 운행 적음/대신/원거리 아님 · 추가 시간 5분 이상 적음."""
    if rec.get("status") not in ("ok", "tight") or rec.get("overall") is None:
        return None
    near = next((x["first"] for x in rec["criteria"] if x["key"] == "near"), None)
    if near is None or near == rec["overall"]:
        return None
    by = {r["mid"]: r for r in rows}
    r, best = by.get(near), by.get(rec["overall"])
    if (r is None or best is None or r.get("few") or r.get("support") or r.get("far_m") or r.get("far_min")
            or r["ok_share"] < NEAR_ALT_OK):
        return None
    gap = best["delta_med"] - r["delta_med"]
    if gap < NEAR_ALT_GAP:
        return None
    return {"mid": near, "name": r["name"], "ok_share": r["ok_share"], "gap": gap}


def geocode(q: str):
    q = (q or "").strip()
    if len(q) < 2:
        raise ValueError("주소를 2자 이상 넣으세요")
    kid, key = os.environ.get("NAVER_MAPS_API_KEY_ID", ""), os.environ.get("NAVER_MAPS_API_KEY", "")
    if not kid or not key:
        raise ValueError("NAVER 지도 키가 설정되지 않았습니다")
    r = requests.get(GEO_URL, params={"query": q[:200]}, timeout=10,
                     headers={"x-ncp-apigw-api-key-id": kid, "x-ncp-apigw-api-key": key})
    if r.status_code != 200:
        raise RuntimeError(f"주소 검색 실패 HTTP {r.status_code}")
    items = []
    for a in (r.json().get("addresses") or [])[:5]:
        items.append({"road": a.get("roadAddress"), "jibun": a.get("jibunAddress"),
                      "lat": float(a["y"]), "lng": float(a["x"])})
    return {"query": q, "items": items}


# ---------- [P9-3] NAVER 길찾기 확인 (버튼 실행 · 노선 3 × 대표 날 2 = 호출 최대 6 · 같은 구간 6시간 재사용) ----------
#   호출 = route_leg_service._d5 (naver_call_log 기록 · 하루/월 한도 · ROUTE_LEGS_MODE=live 확인 그대로), purpose='sim'
#   _take_call은 'sim' 몫을 따로 빼지 않음 → 여기서 하루 SIM_VERIFY_DAILY회로 먼저 막음 (backfill·preview 몫 보호)
SIM_VERIFY_DAILY = int(os.environ.get("SIM_VERIFY_DAILY", "120"))   # [P9-3b] 시각 보정 호출 추가 → 확인 1회 최대 12회
VERIFY_TTL = 21600
VERIFY_KEEP = 500
_vcache: dict = {}
SQL_SIM_CALLS = """SELECT COALESCE(SUM(n), 0) AS n FROM naver_call_log
WHERE call_date = :d AND api = :api AND purpose = 'sim'"""


def _sim_calls():
    from app.services import route_leg_service as rls
    return int(dash_db.rows(SQL_SIM_CALLS, {"d": _today(), "api": rls.API})[0]["n"] or 0)


def _d5_legs(prev, c, nxt, cnt):
    from app.services import route_leg_service as rls
    from app.services.route_leg_calc import split_legs
    pts = [prev, c] + ([nxt] if nxt else [])
    key = tuple(round(float(v), 5) for p in pts for v in (p["lat"], p["lng"]))
    now = time.time()
    with _lock:
        hit = _vcache.get(key)
    if hit and now - hit[0] < VERIFY_TTL:
        return hit[1], True
    if _sim_calls() >= SIM_VERIFY_DAILY:
        raise ValueError(f"오늘 시뮬레이션 길찾기 확인 한도 {SIM_VERIFY_DAILY}회를 모두 썼습니다 — 내일 다시 (환경변수 SIM_VERIFY_DAILY)")
    nodes = [{"lat": float(p["lat"]), "lng": float(p["lng"])} for p in pts[1:]]
    try:
        code, route = rls._d5({"lat": float(prev["lat"]), "lng": float(prev["lng"])}, nodes, {}, "sim")
    except rls.StopCalls as ex:
        raise ValueError(f"NAVER 호출 불가: {ex}")
    cnt[0] += 1
    legs = split_legs(route, len(nodes)) if code == 0 else None
    if legs:
        out = {"code": code, "legs": [{"min": g["duration_ms"] / 60000, "km": g["distance_m"] / 1000} for g in legs]}
    elif code == 1 and len(nodes) == 1:
        out = {"code": code, "legs": [{"min": 0.0, "km": 0.0}]}
    else:
        out = {"code": code, "legs": None}
    with _lock:
        _vcache[key] = (now, out)
        if len(_vcache) > VERIFY_KEEP:
            for k in sorted(_vcache, key=lambda k: _vcache[k][0])[:len(_vcache) - VERIFY_KEEP]:
                _vcache.pop(k, None)
    return out, False


def _verdict(items):
    ds = [i["diff"] for i in items if i["diff"] is not None]
    if not ds:
        return "확인 불가"
    md = median(ds)
    if all(abs(d) <= sc.ERR_P75 for d in ds):
        v = f"추정과 일치 (±{sc.ERR_P75:g}분)"
    elif md > sc.ERR_P75:
        v = f"실제가 약 {md:.1f}분 더 걸림"
    elif md < -sc.ERR_P75:
        v = f"실제가 약 {-md:.1f}분 덜 걸림"
    else:
        v = "대체로 일치 (일부 날 차이 큼)"
    if any(i["real_fail"] is not None and i["real_fail"] != i["est_fail"] for i in items):
        v += " · 시간 조건 판정 바뀐 날 있음"
    return v


def verify(body: dict):
    """[P9-3] 신규 1곳 — 추천(조건부) + 기준별 1순위 최대 3노선 × 대표 날 2일을 NAVER Directions 5로 확인."""
    meal = _meal(body.get("meal"))
    kind = body.get("kind") or "all"

    def _d(v):
        return datetime.strptime(v, "%Y-%m-%d").date() if v else None
    s, e, wds = _range(kind, _d(body.get("from")), _d(body.get("to")), body.get("weekdays"))
    if not body.get("cand"):
        raise ValueError("확인할 신규 배송지를 넣으세요")
    c = _cand(body["cand"], 0)
    data = _plans(kind, s, e, wds, meal)
    opts, cond = _opts(body), _cond(body)   # [P9-4a] 판정과 같은 보기
    P = _view(data, opts)["plans"]
    n_days = len(data["days"])
    sup = sc.support_mids(P)
    rows = sc.route_rows(P, c, data["costs"], data["names"], n_days, sup)
    rec = sc.recommend(rows, cond)
    by = {r["mid"]: r for r in rows}
    mids = [int(m) for m in (body.get("mids") or []) if int(m) in by]
    if not mids:
        mids = [rec["overall"] or rec.get("fallback")] + [x["first"] for x in rec["criteria"]]
    mids = list(dict.fromkeys(m for m in mids if m is not None))[:sc.VERIFY_ROUTES]
    cnt, out, pend = [0], [], []   # [P9-3c] 보정 배수 = 전부 잰 뒤 계산
    for mid in mids:
        plans = P.get(mid) or []
        pk = {p["key"]: p for p in plans}
        items = []
        for vp in sc.verify_days(plans, c):
            it = {"day": vp["day"], "k": vp["k"], "prev_name": vp["prev"].get("name"),
                  "next_name": (vp["next"] or {}).get("name"), "est_delta": _r(vp["est_delta"]),
                  "est_fail": bool(vp["est_fail"]), "real_delta": None, "diff": None, "real_fail": None,
                  "newly": None, "real_after": None, "cached": False, "error": None}
            res, it["cached"] = _d5_legs(vp["prev"], c, vp["next"], cnt)
            if not res["legs"]:
                it["error"] = f"경로 없음 (NAVER code {res['code']})"
            else:
                g = res["legs"]
                f, base_min = None, None   # [P9-3b] 같은 시각 앞→뒤 · [P9-3c] 5분 미만·마지막 순서 = 이번 확인 중앙
                if vp["next"] is not None and len(g) > 1:
                    bres, _ = _d5_legs(vp["prev"], vp["next"], None, cnt)
                    if bres["legs"]:
                        base_min = bres["legs"][0]["min"]
                        if base_min >= sc.TF_MIN_BASE:
                            f = sc.time_factor(vp["next"]["leg_min"], base_min)
                pend.append((it, pk[vp["key"]], vp, g, f, base_min))
            items.append(it)
        r = by.get(mid) or {}
        out.append({"mid": mid, "name": data["names"].get(mid, str(mid)), "delta_med": _r(r.get("delta_med")),
                    "ok_share": _r(r.get("ok_share"), 3), "verdict": None, "items": items})
    fs = [x[4] for x in pend if x[4] is not None]
    f0 = median(fs) if fs else 1.0
    for it, plan, vp, g, f, base_min in pend:
        ff = f if f is not None else f0
        ev = sc.verify_eval(plan, c, vp, g[0]["min"], g[1]["min"] if len(g) > 1 else None,
                            g[0]["km"], g[1]["km"] if len(g) > 1 else None, f=ff)
        it.update({"real_delta": _r(ev["delta"]), "diff": _r(ev["delta"] - vp["est_delta"]),
                   "real_fail": ev["fail"], "newly": ev["newly"] or None, "real_after": _r(ev["after_min"]),
                   "tf": _r(ff, 2), "tf_src": "same" if f is not None else ("median" if fs else "none"),
                   "base_now": _r(base_min)})
    for o in out:
        o["verdict"] = _verdict(o["items"])
    return {"meta": {"kind": kind, "from": s.isoformat(), "to": e.isoformat(), "days": n_days},
            "routes": out, "calls": {"new": cnt[0], "today": _sim_calls(), "cap": SIM_VERIFY_DAILY}}
