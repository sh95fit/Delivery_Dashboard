"""[P8-a-1] 매출·비용 분석 — 순수 함수 (DB 없음, 단위 테스트 대상). ROADMAP.md 3장.

- 비용 원천: fact_cost_day(계정×일 물류비) · fact_cost_stop(배송 건 + 부가 포인트 배분)
- 고객사 순위 = 배송 건 비용만 (부가 포인트는 담당자 판단용으로 노선 순위에만 따로) — 2026-12-15 결정 A
- 직원식: 비용은 부담(카드 internal_cost로 따로), 고객사 순위에서는 제외
"""
from __future__ import annotations

from datetime import date, timedelta

ANALYSIS_FROM = date(2026, 9, 1)     # 비용 신뢰 시작일 (ROADMAP 1장)
COST_LAG_DAYS = 2                    # 오늘·어제는 배송 스냅샷·배분 없음
DIMS = ("manager", "account")
NO_KEY = -1                          # 계정·고객사 없음 (fact_cost_stop manager_key와 같은 규칙)
EXTRA_LABEL = {
    "prep": "출발 전", "wait": "대기", "return": "복귀", "after_return": "복귀 후", "long_gap": "장시간 공백",
    "after_off": "퇴근 후", "ride_along": "동승", "no_delivery": "배송 없음", "unassigned": "계정 미지정",
    "off_route": "배송 외 근무",
}


def check_dim(dim: str) -> None:
    if dim not in DIMS:
        raise ValueError(f"기준은 {', '.join(DIMS)} 중 하나")


def clip(frm: date, to: date, today: date) -> tuple[date, date, list[str]]:
    """조회 기간 -> 비용 확정 구간으로 자름. 겹치지 않으면 ValueError."""
    if to < frm:
        raise ValueError("조회 종료일이 시작일보다 빠릅니다")
    last = today - timedelta(days=COST_LAG_DAYS)
    a, b = max(frm, ANALYSIS_FROM), min(to, last)
    if a > b:
        raise ValueError(f"비용 확정 기간({ANALYSIS_FROM.isoformat()} ~ {last.isoformat()})과 겹치지 않습니다")
    notes = []
    if frm < ANALYSIS_FROM:
        notes.append(f"{ANALYSIS_FROM.isoformat()} 이전은 비용 미확정이라 제외")
    if to > last:
        notes.append(f"{(last + timedelta(days=1)).isoformat()} 이후는 비용 배분 전이라 제외")
    return a, b, notes


def ratio(a, b):
    return round(a / b * 100, 1) if b else None


def _meal_ok(row_meal, meal: str) -> bool:
    return meal == "all" or row_meal == meal


def _key(v) -> int:
    return NO_KEY if v is None else int(v)


def cost_summary(alloc: list[dict], meal: str) -> dict:
    """alloc = fact_cost_stop 그룹 행 {row_kind, extra_kind, meal, is_internal, n, cost_total, ...}.
    식사 탭: 배송 건은 그 식사, 부가 포인트는 meal이 같은 줄만 (식사 없는 줄은 전체 탭에만)."""
    out = {"stop_cost": 0, "stop_n": 0, "internal_cost": 0, "internal_n": 0, "extra_cost": 0}
    extras: dict = {}
    for r in alloc:
        if not _meal_ok(r.get("meal"), meal):
            continue
        c, n = int(r.get("cost_total") or 0), int(r.get("n") or 0)
        if r["row_kind"] == "stop":
            out["stop_cost"] += c
            out["stop_n"] += n
            if r.get("is_internal"):
                out["internal_cost"] += c
                out["internal_n"] += n
        else:
            k = r.get("extra_kind") or "etc"
            e = extras.setdefault(k, {"kind": k, "label": EXTRA_LABEL.get(k, k), "n": 0, "cost": 0})
            e["n"] += n
            e["cost"] += c
            out["extra_cost"] += c
    out["alloc_total"] = out["stop_cost"] + out["extra_cost"]
    out["extras"] = sorted(extras.values(), key=lambda x: -x["cost"])
    return out


def extra_no_meal(alloc: list[dict]) -> int:
    """[P8-a-2] 식사 없는 부가 포인트 합 — 식사 탭 물류비에서 빠지는 금액 (전체 탭에만 포함)."""
    return sum(int(r.get("cost_total") or 0) for r in alloc if r["row_kind"] != "stop" and not r.get("meal"))


def cards(rev: dict, day_total: int, cs: dict, meal: str) -> dict:
    """rev = sales_calc.totals 결과. 전체 탭 물류비 = fact_cost_day 합 (물류비 화면과 같은 숫자)."""
    cost = day_total if meal == "all" else cs["alloc_total"]
    net = int(rev.get("net_revenue") or 0)
    stops = int(rev.get("stops") or 0)
    meals = int(rev.get("meals") or 0)
    return {
        "net_revenue": net, "cost": cost, "cost_rate": ratio(cost, net), "contribution": net - cost,
        "stops": stops, "meals": meals,
        "cost_per_stop": round(cost / stops) if stops else None,
        "cost_per_meal": round(cost / meals) if meals else None,
        "stop_cost": cs["stop_cost"], "extra_cost": cs["extra_cost"],
        "internal_cost": cs["internal_cost"], "internal_n": cs["internal_n"],
        "alloc_gap": (day_total - cs["alloc_total"]) if meal == "all" else None,
    }


def cost_by_day(cost_day: list[dict], alloc: list[dict], meal: str) -> dict:
    out: dict = {}
    if meal == "all":
        for r in cost_day:
            out[r["work_date"]] = out.get(r["work_date"], 0) + int(r.get("cost_total") or 0)
        return out
    for r in alloc:
        if r.get("meal") == meal:
            out[r["work_date"]] = out.get(r["work_date"], 0) + int(r.get("cost_total") or 0)
    return out


def series(dates: list, rev_by_day: dict, cost_by: dict, is_open) -> list[dict]:
    out = []
    for d in dates:
        r, c = int(rev_by_day.get(d, 0)), int(cost_by.get(d, 0))
        out.append({"date": d.isoformat(), "weekday": d.weekday(), "open": bool(is_open(d)),
                    "net_revenue": r, "cost": c, "contribution": r - c, "cost_rate": ratio(c, r)})
    return out


def _row(acc: dict, k: int, name) -> dict:
    return acc.setdefault(k, {"key": k, "name": name, "net_revenue": 0, "stops": 0,
                              "stop_cost": 0, "extra_cost": 0, "internal_cost": 0})


def _finish(rows, with_extras: bool) -> list[dict]:
    out = []
    for r in rows:
        cost = r["stop_cost"] + (r["extra_cost"] if with_extras else 0)
        out.append({**r, "cost": cost, "contribution": r["net_revenue"] - cost,
                    "cost_rate": ratio(cost, r["net_revenue"]),
                    "cost_per_stop": round(r["stop_cost"] / r["stops"]) if r["stops"] else None})
    return sorted(out, key=lambda x: (-x["net_revenue"], x["key"]))


def rank_managers(stops: list[dict], alloc: list[dict], meal: str, names: dict) -> list[dict]:
    """노선(계정) 순위 = 배송 건 비용 + 부가 포인트 (열 분리). stops = 식사 탭 적용된 매출 배송 건."""
    acc: dict = {}
    nm = lambda k: names.get(k) or ("계정 미지정" if k == NO_KEY else f"계정 {k}")  # noqa: E731
    for s in stops:
        k = _key(s.get("manager_id"))
        _row(acc, k, nm(k))["net_revenue"] += int(s.get("net_revenue") or 0)
    for x in alloc:
        if not _meal_ok(x.get("meal"), meal):
            continue
        k = _key(x.get("manager_key"))
        r, c = _row(acc, k, nm(k)), int(x.get("cost_total") or 0)
        if x["row_kind"] == "stop":
            r["stop_cost"] += c
            r["stops"] += int(x.get("n") or 0)
            if x.get("is_internal"):
                r["internal_cost"] += c
        else:
            r["extra_cost"] += c
    return _finish(acc.values(), with_extras=True)


def rank_accounts(stops: list[dict], alloc: list[dict], meal: str) -> list[dict]:
    """고객사 순위 = 배송 건 비용만, 직원식 제외."""
    acc: dict = {}
    for s in stops:
        if s.get("is_internal"):
            continue
        _row(acc, _key(s.get("account_id")), None)["net_revenue"] += int(s.get("net_revenue") or 0)
    for x in alloc:
        if x["row_kind"] != "stop" or x.get("is_internal") or not _meal_ok(x.get("meal"), meal):
            continue
        r = _row(acc, _key(x.get("account_id")), None)
        r["stop_cost"] += int(x.get("cost_total") or 0)
        r["stops"] += int(x.get("n") or 0)
    return _finish(acc.values(), with_extras=False)


# ---------------------------------------------------------------- [P8-a-3] 고객사 비용 근거
DETAIL_LIMIT = 300
TIME_PARTS = (("drive_ms", "운전"), ("dwell_ms", "처리"), ("extra_ms", "특이 시간"), ("entry_ms", "노선 진입"))
SUM_KEYS = ("time_cost", "veh_cost", "fuel_cost", "inc_cost",
            "drive_ms", "dwell_ms", "extra_ms", "entry_ms", "dist_m", "entry_m")


def _iso(v) -> str:
    return v.isoformat() if hasattr(v, "isoformat") else str(v)


def main_factor(parts: dict, flags) -> str | None:
    """배송 건 비용의 주요인 = 가장 큰 시간 항목 (취소·경로 없음은 그 사유)."""
    if "cancelled" in flags:
        return "취소"
    if "no_route" in flags:
        return "균등 배분"
    key, label = max(TIME_PARTS, key=lambda p: parts.get(p[0], 0))
    return label if parts.get(key, 0) > 0 else None


def account_detail(rows: list[dict], gaps: list[dict], limit: int = DETAIL_LIMIT) -> dict:
    """rows = 고객사 배송 건 줄(fact_cost_stop + fact_stop_day), gaps = 그 배송지에 연결된 장시간 공백(간접비).
    고객사 순위 비용(직접비)과 같은 합계 + 표시(flags)별 건수·비용 + 배송 건별 근거."""
    from statistics import median
    gap_by: dict = {}
    for g in gaps:
        a = gap_by.setdefault((_iso(g["work_date"]), int(g["manager_key"]), g.get("ref_stop_key")), [0, 0])
        a[0] += int(g.get("extra_ms") or 0)
        a[1] += int(g.get("cost_total") or 0)
    s = {k: 0 for k in SUM_KEYS}
    s.update(n=0, cancelled=0, cost=0, gap_n=0, gap_ms=0, gap_cost=0)
    fl: dict = {}
    out = []
    for r in rows:
        flags = sorted(r.get("flags") or [])
        d = _iso(r["work_date"])
        mk = int(r["manager_key"])
        gm, gc = gap_by.get((d, mk, r.get("stop_key")), (0, 0))
        x = {k: int(r.get(k) or 0) for k in SUM_KEYS}
        cost = int(r.get("cost_total") or 0)
        main = main_factor(x, flags)
        x.update(work_date=d, manager_key=mk, manager_name=r.get("manager_name"),
                 address_name=r.get("address_name"), meal=r.get("meal"), meals=int(r.get("meals") or 0),
                 cluster_size=r.get("cluster_size"), cost=cost, flags=flags, gap_ms=gm, gap_cost=gc, main=main)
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
    s["avg"] = round(sum(live) / len(live)) if live else None
    s["median"] = int(round(median(live))) if live else None
    flags_out = sorted(({**e, "share": ratio(e["cost"], s["cost"])} for e in fl.values()),
                       key=lambda e: (-e["cost"], e["flag"]))
    out.sort(key=lambda x: (-x["cost"], x["work_date"]))
    return {"summary": s, "flags": flags_out, "rows": out[:limit], "total_rows": len(out)}

