"""[P8-a-1 · P8-a-4] 매출·비용 분석 — 순수 함수 (DB 없음, 단위 테스트 대상). ROADMAP.md 3장.

용어 (P8-a-4 확정, 화면 terms.tsx와 같은 정의)
- 물류비 = 노선(계정)×일 비용 전체 (fact_cost_day, 물류비 화면과 같은 숫자) = 배송 직접비 + 운영 공통비 + 예외 비용
- 배송 직접비 = 배송 건 하나에 귀속: 들어오는 운전 + 처리 + 추가 소요(30분까지) + 노선 진입 몫 (fact_cost_stop stop 줄)
- 운영 공통비 = 정상 운영이지만 특정 배송 건에 귀속할 수 없음 (OPS_KINDS). '공통비 포함' 기준에서
  그날 그 노선 배송 건에 직접비 비중대로 나눔 (식사 있는 줄은 같은 식사 배송 건에, 없으면 그날 전체)
- 예외 비용 = 특이 케이스 (EXC_KINDS) — 고객사에 나누지 않고 따로 표시
- 단가: 총 = 물류비 / 배송 건, 정상 = (물류비 - 예외 비용) / 배송 건, 배송 = 직접비 / 배송 건
- 직원식: 비용은 부담(따로 합계), 고객사 순위에서는 제외
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median

from app.services.cost_alloc_calc import DETOUR_FLAG_MS, LONG_GAP_MS, split_int
from app.services.sales_calc import region_label

ANALYSIS_FROM = date(2026, 9, 1)     # 물류비 적용 시작일 (고정값, 과거 입력 보정 P8-0c 후 앞당김)
COST_LAG_DAYS = 1                    # [P8-b-2a-1] 오늘만 제외 (어제 = 새벽 2시 저장 · 저장 전이면 saved_to로 자름)
DIMS = ("manager", "account", "region")
NO_KEY = -1                          # 계정·고객사 없음 (fact_cost_stop manager_key와 같은 규칙)
DETAIL_LIMIT = 300
EXTRA_LABEL = {   # [P8-a-5] 측정 구간이 이름에서 드러나게 (화면 terms.tsx KIND_INFO와 같게)
    "prep": "출근 후 출발 준비", "wait": "회차 사이 대기", "return": "복귀 운전", "after_return": "복귀 후 퇴근까지",
    "long_gap": "추가 소요 30분 초과분", "after_off": "현장 퇴근 후", "ride_along": "동승 인건비", "no_delivery": "배송 없는 날",
    "unassigned": "노선 미지정", "off_route": "월급제 운행 외 시간",
    "ops_over": "공통비 상한 초과분",
    "backup_standby": "백업 관리자 대기", "vacancy_paid": "결원(유급)",   # [P8-a-21]
}
OPS_KINDS = ("prep", "return", "after_return", "wait", "off_route", "ride_along", "after_off",
             "backup_standby", "vacancy_paid")
POOL_KINDS = ("backup_standby", "vacancy_paid")   # [P8-a-21] 그날 전체 노선 배송 건에 나눔 · 공통비 상한 제외
EXC_KINDS = ("long_gap", "no_delivery", "unassigned", "ops_over")
TIME_PARTS = (("drive_ms", "운전"), ("dwell_ms", "처리"), ("extra_ms", "추가 소요"), ("entry_ms", "노선 진입"))
SUM_KEYS = ("time_cost", "veh_cost", "fuel_cost", "inc_cost",
            "drive_ms", "dwell_ms", "extra_ms", "entry_ms", "dist_m", "entry_m")


def group_of(kind) -> str:
    """ops = 운영 공통비 / exc = 예외 비용. 모르는 종류는 예외 (고객사에 나누지 않는 쪽이 안전)."""
    return "ops" if kind in OPS_KINDS else "exc"


def check_dim(dim: str) -> None:
    if dim not in DIMS:
        raise ValueError(f"기준은 {', '.join(DIMS)} 중 하나")


def clip(frm: date, to: date, today: date, saved_to: date | None = None) -> tuple[date, date, list[str]]:
    """조회 기간 -> 비용 확정 구간으로 자름. 겹치지 않으면 ValueError."""
    if to < frm:
        raise ValueError("조회 종료일이 시작일보다 빠릅니다")
    last = today - timedelta(days=COST_LAG_DAYS)
    if saved_to is not None and saved_to < last:   # [P8-b-2a-1] 비용 배분 저장 전 날짜 제외
        last = saved_to
    a, b = max(frm, ANALYSIS_FROM), min(to, last)
    if a > b:
        raise ValueError(f"비용 확정 기간({ANALYSIS_FROM.isoformat()} ~ {last.isoformat()})과 겹치지 않습니다")
    notes = []
    if frm < ANALYSIS_FROM:
        notes.append(f"{ANALYSIS_FROM.isoformat()} 이전은 물류비 미적용이라 제외")
    if to > last:
        notes.append(f"{(last + timedelta(days=1)).isoformat()} 이후는 비용 배분 전이라 제외")
    return a, b, notes


def ratio(a, b):
    return round(a / b * 100, 1) if b else None


def _i(v) -> int:
    return int(v or 0)


def _meal_ok(row_meal, meal: str) -> bool:
    return meal == "all" or row_meal == meal


def _key(v) -> int:
    return NO_KEY if v is None else int(v)


def _iso(v) -> str:
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def _move(r: dict) -> tuple[int, int, int]:
    """(이동 거리 m, 운전 ms, 유류비). 배송 건 = 구간 + 노선 진입, 복귀 = 복귀 경로, 그 외 = 유류비만."""
    fuel = _i(r.get("fuel"))
    if r["row_kind"] == "stop":
        return _i(r.get("dist_m")) + _i(r.get("entry_m")), _i(r.get("drive_ms")) + _i(r.get("entry_ms")), fuel
    if r.get("extra_kind") == "return":
        return _i(r.get("dist_m")), _i(r.get("extra_ms")), fuel
    return 0, 0, fuel


OPS_CAP = 1.5   # [P8-a-11] 그날 노선 운영 공통비 상한 = 직접비 x 1.5 (9~12월: 다른 노선 최대 약 1.04)


def cap_ops(alloc: list[dict], cap: float = OPS_CAP) -> list[dict]:
    """[P8-a-11] 같은 날·같은 노선 운영 공통비가 배송 직접비 x cap을 넘으면 넘는 부분을 예외 비용 ops_over로 옮김.
    배송이 거의 없는 날 월급제 운행 외 시간이 몇 건에 몰려 고객사 단가가 튀는 것 방지.
    줄 합계(물류비) 불변 · 저장값(fact_cost_stop) 그대로 — 분석 계산에서만. 직접비 0이면 그대로."""
    by: dict = {}
    for i, r in enumerate(alloc):
        by.setdefault((r["work_date"], _key(r.get("manager_key"))), []).append(i)
    out = list(alloc)
    extra: list[dict] = []
    for idx in by.values():
        d = sum(_i(alloc[i].get("cost_total")) for i in idx if alloc[i]["row_kind"] == "stop")
        ops = [i for i in idx if alloc[i]["row_kind"] != "stop" and group_of(alloc[i].get("extra_kind")) == "ops"
               and alloc[i].get("extra_kind") not in POOL_KINDS and _i(alloc[i].get("cost_total")) > 0]
        s = sum(_i(alloc[i].get("cost_total")) for i in ops)
        limit = int(d * cap)
        if d <= 0 or s <= limit:
            continue
        keep = split_int(limit, [_i(alloc[i].get("cost_total")) for i in ops])
        first = True
        for i, k in zip(ops, keep):
            r = alloc[i]
            over = _i(r.get("cost_total")) - k
            out[i] = {**r, "cost_total": k}
            if over:
                extra.append({**r, "extra_kind": "ops_over", "cost_total": over, "n": 1 if first else 0,
                              "extra_ms": 0, "drive_ms": 0, "entry_ms": 0, "dist_m": 0, "entry_m": 0,
                              "fuel": 0, "charge": 0})
                first = False
    return out + extra


def common_shares(alloc: list[dict]) -> tuple[list[dict], dict]:
    """운영 공통비 -> 같은 날·같은 노선 배송 건(그룹 줄)에 직접비 비중대로 (정수, 합 보존).
    반환 (줄별 {종류: 몫}, 나눌 배송 건이 없는 몫 {manager_key: {종류: 금액}})."""
    shares: list[dict] = [{} for _ in alloc]
    unalloc: dict = {}
    by_rd: dict = {}
    for i, r in enumerate(alloc):
        by_rd.setdefault((r["work_date"], _key(r.get("manager_key"))), []).append(i)
    day_stops: dict = {}   # [P8-a-21] POOL_KINDS = 그날 전체 노선 배송 건
    for i, r in enumerate(alloc):
        if r["row_kind"] == "stop":
            day_stops.setdefault(r["work_date"], []).append(i)
    for (_, mk), idx in by_rd.items():
        stops = [i for i in idx if alloc[i]["row_kind"] == "stop"]
        for i in idx:
            r = alloc[i]
            k = r.get("extra_kind") or "etc"
            c = _i(r.get("cost_total"))
            if r["row_kind"] == "stop" or group_of(k) != "ops" or not c:
                continue
            m = r.get("meal")
            if k in POOL_KINDS:
                tgt = day_stops.get(r["work_date"], [])
            else:
                tgt = [j for j in stops if m and alloc[j].get("meal") == m] or stops
            if not tgt:
                per = unalloc.setdefault(mk, {})
                per[k] = per.get(k, 0) + c
                continue
            w = [max(_i(alloc[j].get("cost_total")), 0) for j in tgt]
            if not sum(w):
                w = [_i(alloc[j].get("n")) for j in tgt]
            for j, v in zip(tgt, split_int(c, w)):
                if v:
                    shares[j][k] = shares[j].get(k, 0) + v
    return shares, unalloc


def _kind(acc: dict, k: str) -> dict:
    return acc.setdefault(k, {"kind": k, "label": EXTRA_LABEL.get(k, k), "group": group_of(k),
                              "n": 0, "ms": 0, "cost": 0})


def cost_summary(alloc: list[dict], meal: str, shares=None, unalloc=None) -> dict:
    """전체 탭: 모든 줄. 식사 탭: 그 식사 배송 건 + 그 배송 건에 나눈 운영 공통비 몫 + 그 식사 예외 비용.
    식사를 가를 수 없는 비용(식사 없는 예외·배분 불가 공통비)은 no_meal (전체 탭에만 포함)."""
    if shares is None:
        shares, unalloc = common_shares(alloc)
    unalloc = unalloc or {}
    out = dict.fromkeys(("direct", "stop_n", "ops", "exc", "ops_unalloc", "no_meal", "internal_direct",
                         "internal_common", "internal_n", "dist_m", "drive_ms", "fuel", "charge"), 0)
    kinds: dict = {}
    for r, sh in zip(alloc, shares):
        c, rm = _i(r.get("cost_total")), r.get("meal")
        if r["row_kind"] == "stop":
            if not _meal_ok(rm, meal):
                continue
            n, com = _i(r.get("n")), sum(sh.values())
            out["direct"] += c
            out["stop_n"] += n
            out["ops"] += com
            for k, v in sh.items():
                _kind(kinds, k)["cost"] += v
            if r.get("is_internal"):
                out["internal_direct"] += c
                out["internal_common"] += com
                out["internal_n"] += n
        else:
            k = r.get("extra_kind") or "etc"
            if group_of(k) == "ops":
                if meal == "all":
                    e = _kind(kinds, k)
                    e["n"] += _i(r.get("n"))
                    e["ms"] += _i(r.get("extra_ms"))
                if not _meal_ok(rm, meal):
                    continue
            elif _meal_ok(rm, meal):
                e = _kind(kinds, k)
                e["n"] += _i(r.get("n"))
                e["ms"] += _i(r.get("extra_ms"))
                e["cost"] += c
                out["exc"] += c
            else:
                if not rm:
                    out["no_meal"] += c
                continue
        dm, drv, fu = _move(r)
        out["dist_m"] += dm
        out["drive_ms"] += drv
        out["fuel"] += fu
        out["charge"] += _i(r.get("charge"))
    lost = sum(sum(v.values()) for v in unalloc.values())
    if meal == "all":
        for per in unalloc.values():
            for k, v in per.items():
                _kind(kinds, k)["cost"] += v
        out["ops_unalloc"] = lost
        out["ops"] += lost
    else:
        out["no_meal"] += lost
    out["total"] = out["direct"] + out["ops"] + out["exc"]
    out["kinds"] = sorted(kinds.values(), key=lambda x: (x["group"] != "ops", -x["cost"]))
    return out


def cards(rev: dict, day_total: int, cs: dict, meal: str) -> dict:
    """전체 탭 물류비 = fact_cost_day 합 (물류비 화면과 같은 숫자). 식사 탭 = cost_summary total."""
    total = day_total if meal == "all" else cs["total"]
    net, stops, meals = _i(rev.get("net_revenue")), _i(rev.get("stops")), _i(rev.get("meals"))
    per = lambda v: round(v / stops) if stops else None  # noqa: E731
    return {
        "net_revenue": net, "cost": total, "cost_rate": ratio(total, net), "contribution": net - total,
        "direct": cs["direct"], "ops": cs["ops"], "exc": cs["exc"],
        "direct_rate": ratio(cs["direct"], net), "contribution_direct": net - cs["direct"],
        "stops": stops, "meals": meals,
        "unit_total": per(total), "unit_normal": per(total - cs["exc"]), "unit_direct": per(cs["direct"]),
        "cost_per_meal": round(total / meals) if meals else None,
        "internal_cost": cs["internal_direct"] + cs["internal_common"], "internal_n": cs["internal_n"],
        "dist_km": round(cs["dist_m"] / 1000, 1), "drive_min": round(cs["drive_ms"] / 60000),
        "fuel": cs["fuel"], "charge": cs["charge"], "oil": cs["fuel"] - cs["charge"], "cost_per_km": round(total / (cs["dist_m"] / 1000)) if cs["dist_m"] else None,
        "no_meal": cs["no_meal"] if meal != "all" else None, "ops_unalloc": cs["ops_unalloc"],
        "alloc_gap": (day_total - cs["total"]) if meal == "all" else None,
    }


def use_live_meals(cd: dict, stops: list[dict]) -> dict:
    """[P8-a-15] 카드 식수·1식당 물류비 = 취소 제외 (순위 1식당 단가와 같은 기준). meals_cancelled = 뺀 식수."""
    live = sum(_i(s.get("meals")) for s in stops if not s.get("cancelled"))
    cd["meals_cancelled"] = max(0, _i(cd.get("meals")) - live)
    cd["meals"] = live
    cd["cost_per_meal"] = round(cd["cost"] / live) if live else None
    return cd


def cost_by_day(cost_day: list[dict], alloc: list[dict], meal: str, shares=None) -> dict:
    out: dict = {}
    if meal == "all":
        for r in cost_day:
            out[r["work_date"]] = out.get(r["work_date"], 0) + _i(r.get("cost_total"))
        return out
    if shares is None:
        shares, _ = common_shares(alloc)
    for r, sh in zip(alloc, shares):
        if r.get("meal") != meal:
            continue
        if r["row_kind"] == "stop":
            v = _i(r.get("cost_total")) + sum(sh.values())
        elif group_of(r.get("extra_kind")) == "exc":
            v = _i(r.get("cost_total"))
        else:
            continue
        out[r["work_date"]] = out.get(r["work_date"], 0) + v
    return out


def series(dates: list, rev_by_day: dict, cost_by: dict, is_open) -> list[dict]:
    out = []
    for d in dates:
        r, c = int(rev_by_day.get(d, 0)), int(cost_by.get(d, 0))
        out.append({"date": d.isoformat(), "weekday": d.weekday(), "open": bool(is_open(d)),
                    "net_revenue": r, "cost": c, "contribution": r - c, "cost_rate": ratio(c, r)})
    return out


def _rrow(acc: dict, k: int, name) -> dict:
    return acc.setdefault(k, {"key": k, "name": name, "net_revenue": 0, "stops": 0, "direct": 0, "ops": 0,
                              "exc": 0, "internal_cost": 0, "meals": 0, "dist_m": 0, "drive_ms": 0, "fuel": 0, "charge": 0, "kinds": {}})


def _add_move(r: dict, x: dict) -> None:
    dm, dr, fu = _move(x)
    r["dist_m"] += dm
    r["drive_ms"] += dr
    r["fuel"] += fu
    r["charge"] += _i(x.get("charge"))


def _finish(rows) -> list[dict]:
    out = []
    for r in rows:
        cost, n, net = r["direct"] + r["ops"] + r["exc"], r["stops"], r["net_revenue"]
        kinds = sorted(({"kind": k, "label": EXTRA_LABEL.get(k, k), "group": group_of(k), "cost": v}
                        for k, v in r["kinds"].items()), key=lambda e: -e["cost"])
        out.append({**r, "kinds": kinds, "cost": cost, "contribution": net - cost, "cost_rate": ratio(cost, net),
                    "contribution_direct": net - r["direct"], "cost_rate_direct": ratio(r["direct"], net),
                    "unit_total": round(cost / n) if n else None, "unit_direct": round(r["direct"] / n) if n else None,
                    "dist_km": round(r["dist_m"] / 1000, 1), "drive_min": round(r["drive_ms"] / 60000)})
    return sorted(out, key=lambda x: (-x["net_revenue"], x["key"]))


def rank_managers(stops: list[dict], alloc: list[dict], meal: str, names: dict, shares=None, unalloc=None) -> list[dict]:
    """노선 순위 = 직접비 + 운영 공통비 + 예외 비용 (전체 탭 합 = 물류비)."""
    if shares is None:
        shares, unalloc = common_shares(alloc)
    acc: dict = {}
    nm = lambda k: names.get(k) or ("계정 미지정" if k == NO_KEY else f"계정 {k}")  # noqa: E731
    for s in stops:
        k = _key(s.get("manager_id"))
        r0 = _rrow(acc, k, nm(k))
        r0["net_revenue"] += _i(s.get("net_revenue"))
        if not s.get("cancelled"):   # [P8-a-13] 1식당 단가 분모 = 식수 (취소 제외)
            r0["meals"] += _i(s.get("meals"))
    for x, sh in zip(alloc, shares):
        if not _meal_ok(x.get("meal"), meal):
            continue
        k, kind, c = _key(x.get("manager_key")), x.get("extra_kind") or "etc", _i(x.get("cost_total"))
        r = _rrow(acc, k, nm(k))
        if x["row_kind"] == "stop":
            com = sum(sh.values())
            r["direct"] += c
            r["stops"] += _i(x.get("n"))
            r["ops"] += com
            for kk, v in sh.items():
                r["kinds"][kk] = r["kinds"].get(kk, 0) + v
            if x.get("is_internal"):
                r["internal_cost"] += c + com
        elif group_of(kind) == "exc":
            r["exc"] += c
            r["kinds"][kind] = r["kinds"].get(kind, 0) + c
        _add_move(r, x)
    if meal == "all":
        for k, per in (unalloc or {}).items():
            r = _rrow(acc, k, nm(k))
            for kk, v in per.items():
                r["ops"] += v
                r["kinds"][kk] = r["kinds"].get(kk, 0) + v
    return _finish(acc.values())


def rank_accounts(stops: list[dict], alloc: list[dict], meal: str, shares=None, key=None) -> list[dict]:
    """고객사 순위 = 직접비 + 운영 공통비 몫 (열 분리). 예외 비용 없음, 직원식 제외."""
    if shares is None:
        shares, _ = common_shares(alloc)
    key = key or (lambda r: _key(r.get("account_id")))   # [P8-a-9] 묶음 기준 (기본 고객사)
    acc: dict = {}
    for s in stops:
        if not s.get("is_internal"):
            r0 = _rrow(acc, key(s), None)
            r0["net_revenue"] += _i(s.get("net_revenue"))
            if not s.get("cancelled"):   # [P8-a-13] 1식당 단가 분모
                r0["meals"] += _i(s.get("meals"))
    for x, sh in zip(alloc, shares):
        if x["row_kind"] != "stop" or x.get("is_internal") or not _meal_ok(x.get("meal"), meal):
            continue
        r = _rrow(acc, key(x), None)
        r["direct"] += _i(x.get("cost_total"))
        r["stops"] += _i(x.get("n"))
        r["ops"] += sum(sh.values())
        for kk, v in sh.items():
            r["kinds"][kk] = r["kinds"].get(kk, 0) + v
        _add_move(r, x)
    return _finish(acc.values())


def rank_regions(stops: list[dict], alloc: list[dict], meal: str, shares=None) -> list[dict]:
    """[P8-a-9] 권역(시·구, sales_calc.region_label) 순위 = 고객사 순위와 같은 규칙 (직접비 + 운영 공통비 몫,
    예외 비용·직원식 제외). alloc 줄에 sido·gu 필요 (analysis_service.SQL_ALLOC_REGION).
    화면 행 식별용 key = 순번(매출 높은 순), name = 권역 이름."""
    out = rank_accounts(stops, alloc, meal, shares, key=region_label)
    for i, r in enumerate(out):
        r["name"], r["key"] = r["key"], i
    return out


# ---------------------------------------------------------------- 고객사 비용 근거 (배송 건별 산출)
def main_factor(parts: dict, flags) -> str | None:
    if "cancelled" in flags:
        return "취소"
    if "no_route" in flags:
        return "균등 배분"
    key, label = max(TIME_PARTS, key=lambda p: parts.get(p[0], 0))
    return label if parts.get(key, 0) > 0 else None


def day_basis(b: dict | None) -> dict | None:
    """그날 그 노선 기준 단가 = 항목 금액 ÷ 배분 기준량 (cost_alloc_calc 가중치와 같은 기준)."""
    if not b:
        return None
    tw, vw, dw, n = _i(b.get("time_w")), _i(b.get("veh_w")), _i(b.get("dist_w")), _i(b.get("live_n"))
    tc, vc, fc, ic = _i(b.get("time_cost")), _i(b.get("veh_cost")), _i(b.get("fuel_cost")), _i(b.get("inc_cost"))
    return {"day_cost": _i(b.get("day_cost")), "direct_day": _i(b.get("direct_day")), "ops_day": _i(b.get("ops_day")),
            "no_route": bool(b.get("no_route")),
            "time_cost": tc, "time_min": round(tw / 60000, 1), "time_per_min": round(tc / (tw / 60000)) if tw else None,
            "veh_cost": vc, "veh_min": round(vw / 60000, 1), "veh_per_min": round(vc / (vw / 60000)) if vw else None,
            "fuel_cost": fc, "dist_km": round(dw / 1000, 2), "fuel_per_km": round(fc / (dw / 1000)) if dw else None,
            "inc_cost": ic, "live_n": n, "inc_per_stop": round(ic / n) if n else None}


def no_measure(r: dict, flags) -> str | None:
    """[P8-a-8] 실제 완료 간격을 이 배송 건 하나로 볼 수 없는 사유. None = 비교 가능
    (실제 간격 = 운전 + 처리 + 추가 소요 + 30분 초과분 — 묶음 아닌 일반 배송 건에서만 성립)."""
    if "cancelled" in flags:
        return "cancelled"
    if "no_route" in flags:
        return "no_route"
    if not r.get("prev_stop_key"):
        return "first"
    if "estimated" in flags:
        return "estimated"
    if "completion_doubt" in flags:
        return "doubt"
    if _i(r.get("cluster_size")) > 1:
        return "cluster"
    return None


def account_detail(rows: list[dict], gaps: list[dict], bases: list[dict], gshare: dict,
                   limit: int = DETAIL_LIMIT) -> dict:
    """rows = 고객사 배송 건 줄, gaps = 연결된 장시간 공백(예외 비용), bases = 그날 노선 기준,
    gshare = {(날짜, 노선, 식사): [운영 공통비 몫, 직접비]} (순위와 같은 common_shares 결과)."""
    gap_by: dict = {}
    for g in gaps:
        a = gap_by.setdefault((_iso(g["work_date"]), int(g["manager_key"]), g.get("ref_stop_key")), [0, 0])
        a[0] += _i(g.get("extra_ms"))
        a[1] += _i(g.get("cost_total"))
    base_by = {(_iso(b["work_date"]), int(b["manager_key"])): day_basis(b) for b in bases}
    s = {k: 0 for k in SUM_KEYS}
    s.update(n=0, cancelled=0, cost=0, gap_n=0, gap_ms=0, gap_cost=0, over10_n=0, over30_n=0, measured_n=0)
    s["ops"] = sum(v[0] for v in gshare.values())
    fl: dict = {}
    out = []
    for r in rows:
        flags = sorted(r.get("flags") or [])
        d, mk = _iso(r["work_date"]), int(r["manager_key"])
        gm, gc = gap_by.get((d, mk, r.get("stop_key")), (0, 0))
        x = {k: _i(r.get(k)) for k in SUM_KEYS}
        cost = _i(r.get("cost_total"))
        gs = gshare.get((d, mk, r.get("meal")))
        ops = round(gs[0] * cost / gs[1]) if gs and gs[1] else 0
        x.update(work_date=d, manager_key=mk, manager_name=r.get("manager_name"), address_name=r.get("address_name"),
                 meal=r.get("meal"), meals=_i(r.get("meals")), cluster_size=r.get("cluster_size"), cost=cost,
                 ops_share=ops, cost_full=cost + ops, flags=flags, gap_ms=gm, gap_cost=gc,
                 main=main_factor(x, flags), basis=base_by.get((d, mk)))
        over, why = x["extra_ms"] + gm, no_measure(r, flags)
        x.update(stop_key=r.get("stop_key"), prev_name=r.get("prev_name"), plan_ms=x["drive_ms"] + x["dwell_ms"],
                 over_ms=over, no_measure=why, actual_ms=None if why else x["drive_ms"] + x["dwell_ms"] + over)
        s["measured_n"] += 0 if why else 1
        s["over10_n"] += 1 if over >= DETOUR_FLAG_MS else 0
        s["over30_n"] += 1 if over > LONG_GAP_MS else 0
        out.append(x)
        for k in SUM_KEYS:
            s[k] += x[k]
        s["n"] += 1
        s["cost"] += cost
        if "cancelled" in flags:
            s["cancelled"] += 1
        if gm or gc:
            s["gap_n"] += 1
            s["gap_ms"] += gm
            s["gap_cost"] += gc
        for f in flags:
            e = fl.setdefault(f, {"flag": f, "n": 0, "cost": 0})
            e["n"] += 1
            e["cost"] += cost
    live = [x["cost"] for x in out if "cancelled" not in x["flags"]]
    s["full"] = s["cost"] + s["ops"]
    s["avg"] = round(sum(live) / len(live)) if live else None
    s["median"] = int(round(median(live))) if live else None
    s["avg_full"] = round(s["full"] / len(live)) if live else None
    flags_out = sorted(({**e, "share": ratio(e["cost"], s["cost"])} for e in fl.values()),
                       key=lambda e: (-e["cost"], e["flag"]))
    out.sort(key=lambda x: (-x["cost"], x["work_date"]))
    return {"summary": s, "flags": flags_out, "rows": out[:limit], "total_rows": len(out)}


# ---------------------------------------------------------------- [P8-a-7] 영업 유형별 (특수영업 표)
SPECIAL_KINDS = (("weekday", "평일"), ("saturday", "토요일"), ("subst", "대체공휴일"),
                 ("forced", "지정 영업일"), ("closed", "휴무일"))
SPECIAL_COLS = (("lunch", "중식만"), ("dinner", "석식만"), ("both", "중식+석식"), ("none", "배송 없음"))


def day_kind(d: date, override: dict | None, holiday: str | None) -> str:
    """business_days.day_status와 같은 판정. 날짜별 지정이 규칙보다 우선."""
    if override is not None:
        return "forced" if override.get("is_open") else "closed"
    if d.weekday() == 6:
        return "closed"
    if holiday:
        real = [n for n in holiday.split(";") if n.strip() and "대체" not in n]
        return "closed" if real else "subst"
    return "saturday" if d.weekday() == 5 else "weekday"


def _scell(n: int, net: int, cost: int) -> dict:
    return {"n": n, "net": net, "cost": cost, "avg_net": round(net / n) if n else None,
            "avg_cost": round(cost / n) if n else None, "contribution": net - cost, "rate": ratio(cost, net)}


def special_table(dates: list, stops: list[dict], cost_by: dict, kind_of) -> dict:
    """행 = 영업 유형, 하위 = 그날 배송된 식사 조합(취소 제외). 전체 기준 — 합계 = 전체 탭 카드."""
    net: dict = {}
    has: dict = {}
    for s in stops:
        d = s["work_date"] if isinstance(s["work_date"], date) else date.fromisoformat(str(s["work_date"])[:10])
        net[d] = net.get(d, 0) + _i(s.get("net_revenue"))
        if not s.get("cancelled"):
            has.setdefault(d, set()).add("dinner" if s.get("meal") == "dinner" else "lunch")
    acc: dict = {}
    for d in dates:
        m, c, r = has.get(d, set()), _i(cost_by.get(d)), net.get(d, 0)
        if not m and not c and not r:
            continue
        col = "both" if len(m) == 2 else (next(iter(m)) if m else "none")
        a = acc.setdefault(kind_of(d), {}).setdefault(col, [0, 0, 0])
        a[0] += 1
        a[1] += r
        a[2] += c
    rows, tot = [], [0, 0, 0]
    for k, label in SPECIAL_KINDS:
        cols = acc.get(k)
        if not cols:
            continue
        t = [sum(v[i] for v in cols.values()) for i in range(3)]
        tot = [tot[i] + t[i] for i in range(3)]
        rows.append({"kind": k, "label": label, "total": _scell(*t),
                     "cells": [{"col": c, "label": cl, **_scell(*cols[c])} for c, cl in SPECIAL_COLS if c in cols]})
    return {"rows": rows, "total": _scell(*tot)}


# ---------------------------------------------------------------- [P8-a-21] 백업 관리자 · 결원(유급)
def _vac_why(role: dict) -> str:
    """[P8-a-24b] 배송 없는 날만 들어옴 (배송 있으면 직접비 = 대상 아님).
    휴무 지정(work_offs) 있으면 off(유급 휴무), 없으면 absent(결원). 월급제는 근무 기록 저장 불가라 기록은 보지 않음."""
    return "off" if role.get("off_reason") else "absent"


def reclass_backup(alloc: list[dict], roles: dict) -> list[dict]:
    """종류 이름만 바꿈 (금액·줄 수 불변, 원래 종류 = orig_kind). cap_ops · common_shares 전에 호출.
    roles = {(work_date, manager_key): {"backup": bool, "pay_type": "monthly"|"hourly"|...}}
    - 백업 관리자 노선: 배송 없는 날(no_delivery) · 운행 외 시간(off_route) -> backup_standby
    - [P8-a-21c] 월급제 노선의 배송 없는 날 -> vacancy_paid (백업 배송 여부 무관 · 시급제는 그대로 = 예외 비용)
      사유 vac_why = [P8-a-24b] 배송 없음 → 휴무 지정(off · vac_off = 사유) / 없음(absent = 결원), vac_backup = 백업 관리자가 배송한 날
    둘 다 운영 공통비 — 그날 전체 노선 배송 건에 직접비 비중대로 나눔 (POOL_KINDS)."""
    if not roles:
        return alloc
    has_stop = {(r["work_date"], _key(r.get("manager_key"))) for r in alloc if r["row_kind"] == "stop"}
    backup_days = {d for d, k in has_stop if (roles.get((d, k)) or {}).get("backup")}
    out = []
    for r in alloc:
        k, d = r.get("extra_kind"), r["work_date"]
        role = roles.get((d, _key(r.get("manager_key")))) or {}
        new = None
        if r["row_kind"] != "stop":
            if role.get("backup"):
                if k in ("no_delivery", "off_route"):
                    new = "backup_standby"
            elif k == "no_delivery" and role.get("pay_type") == "monthly":
                new = "vacancy_paid"
        if new == "vacancy_paid":
            out.append({**r, "extra_kind": new, "orig_kind": k,
                        "vac_why": _vac_why(role), "vac_off": role.get("off_reason"), "vac_backup": d in backup_days})
        else:
            out.append({**r, "extra_kind": new, "orig_kind": k} if new else r)
    return out
