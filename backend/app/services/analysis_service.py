"""[P8-a-1] 매출·비용 분석 조회 — 권한: analysis R (permissions.RULES). 규칙은 analysis_calc.

- 매출 = 매출 관리와 같은 원천·계산 (sales_service.load + sales_calc.totals) -> 같은 순매출
- 비용 = fact_cost_day(전체 물류비) · fact_cost_stop(배분). 대시보드 DB SELECT만
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from app.services import analysis_calc as ac
from app.services import calendar_service, dash_db
from app.services import sales_calc as calc
from app.services import sales_service as ss
from app.services.day_aggregate import KST

SQL_COST_DAY = ("SELECT work_date, manager_key, manager_name, cost_total FROM fact_cost_day "
                "WHERE work_date BETWEEN :a AND :b")
SQL_ALLOC = """
SELECT work_date, manager_key, row_kind, extra_kind, account_id, meal, is_internal,
       COUNT(*) AS n, SUM(cost_total) AS cost_total
FROM fact_cost_stop WHERE work_date BETWEEN :a AND :b
GROUP BY work_date, manager_key, row_kind, extra_kind, account_id, meal, is_internal
"""
SQL_MONTHS = ("SELECT month, alloc_version, alloc_saved_at FROM fact_cost_month "
              "WHERE month BETWEEN :a AND :b ORDER BY month")


def _load(frm: date, to: date, meal: str) -> dict:
    calc.check(meal=meal)
    now = datetime.now(KST)
    a, b, notes = ac.clip(frm, to, now.date())
    cur = ss.load(a, b, now)
    for m in dash_db.rows(SQL_MONTHS, {"a": a.replace(day=1), "b": b}):
        if m.get("alloc_saved_at") is None:
            notes.append(f"{m['month']:%Y-%m} 비용 배분 저장 전 — 배분 합계가 물류비와 다를 수 있음")
    return {"a": a, "b": b, "notes": notes, "cur": cur, "stops": calc.pick_meal(cur["stops"], meal),
            "cost_day": dash_db.rows(SQL_COST_DAY, {"a": a, "b": b}),
            "alloc": dash_db.rows(SQL_ALLOC, {"a": a, "b": b})}


def _meta(x: dict, meal: str) -> dict:
    return {"from": x["a"].isoformat(), "to": x["b"].isoformat(), "meal": meal, "notes": x["notes"],
            "analysis_from": ac.ANALYSIS_FROM.isoformat(),
            "pending": x["cur"]["pending"], "failed": x["cur"]["failed"]}


def overview(frm: date, to: date, meal: str = "all") -> dict:
    x = _load(frm, to, meal)
    a, b = x["a"], x["b"]
    is_open = calendar_service.open_checker(a, b)
    rev = calc.totals(x["stops"], a, b, is_open)
    cs = ac.cost_summary(x["alloc"], meal)
    day_total = sum(int(r.get("cost_total") or 0) for r in x["cost_day"])
    by_day: dict = {}
    for s in x["stops"]:
        by_day.setdefault(calc.as_date(s["work_date"]), []).append(s)
    rev_by_day = {d: int(calc.totals(v, d, d, is_open).get("net_revenue") or 0) for d, v in by_day.items()}
    dates = [a + timedelta(days=i) for i in range((b - a).days + 1)]
    cards = ac.cards(rev, day_total, cs, meal)
    cards["extra_no_meal"] = ac.extra_no_meal(x["alloc"]) if meal != "all" else None
    return {"meta": _meta(x, meal), "cards": cards, "extras": cs["extras"],
            "series": ac.series(dates, rev_by_day, ac.cost_by_day(x["cost_day"], x["alloc"], meal), is_open)}


def breakdown(frm: date, to: date, dim: str, meal: str = "all") -> dict:
    ac.check_dim(dim)
    x = _load(frm, to, meal)
    if dim == "manager":
        names = {int(r["manager_key"]): r.get("manager_name") for r in x["cost_day"] if r.get("manager_name")}
        for s in x["stops"]:
            if s.get("manager_id") is not None and s.get("manager_name"):
                names.setdefault(int(s["manager_id"]), s["manager_name"])
        rows = ac.rank_managers(x["stops"], x["alloc"], meal, names)
    else:
        rows = ac.rank_accounts(x["stops"], x["alloc"], meal)
        names = ss._account_names(r["key"] for r in rows if r["key"] != ac.NO_KEY)
        for r in rows:
            r["name"] = "고객사 미연결" if r["key"] == ac.NO_KEY else names.get(r["key"], f"고객사 {r['key']}")
    return {"meta": _meta(x, meal), "dim": dim, "rows": rows}


# ---------------------------------------------------------------- [P8-a-3] 고객사 비용 근거
SQL_ACC_STOPS = """
SELECT c.work_date, c.manager_key, c.stop_key, c.meal, c.cluster_size, c.flags,
       c.drive_ms, c.dwell_ms, c.extra_ms, c.entry_ms, c.dist_m, c.entry_m,
       c.labor + c.labor_est + c.ot_expected + c.extras + c.vat AS time_cost,
       c.vehicle AS veh_cost, c.fuel + c.fuel_est AS fuel_cost, c.incentive AS inc_cost, c.cost_total,
       s.address_name, s.manager_name, s.meals
FROM fact_cost_stop c
LEFT JOIN fact_stop_day s ON s.work_date = c.work_date AND s.stop_key = c.stop_key
WHERE c.row_kind = 'stop' AND NOT c.is_internal AND c.work_date BETWEEN :a AND :b AND {acc}{meal}
"""
SQL_ACC_GAPS = """
SELECT g.work_date, g.manager_key, g.ref_stop_key, g.extra_ms, g.cost_total
FROM fact_cost_stop g
JOIN fact_cost_stop c ON c.work_date = g.work_date AND c.manager_key = g.manager_key
 AND c.stop_key = g.ref_stop_key AND c.row_kind = 'stop'
WHERE g.row_kind = 'extra' AND g.extra_kind = 'long_gap' AND g.work_date BETWEEN :a AND :b
  AND NOT c.is_internal AND {acc}{meal}
"""


def account_detail(frm: date, to: date, account_id: int, meal: str = "all") -> dict:
    """고객사 순위 행 펼치기 — 직접비 산정 근거 (배송 건 줄). 합계 = breakdown(account)의 stop_cost."""
    calc.check(meal=meal)
    a, b, notes = ac.clip(frm, to, datetime.now(KST).date())
    p: dict = {"a": a, "b": b}
    if int(account_id) == ac.NO_KEY:
        acc = "c.account_id IS NULL"
    else:
        acc = "c.account_id = :acc"
        p["acc"] = int(account_id)
    ml = ""
    if meal != "all":
        ml = " AND c.meal = :meal"
        p["meal"] = meal
    rows = dash_db.rows(SQL_ACC_STOPS.format(acc=acc, meal=ml), p)
    gaps = dash_db.rows(SQL_ACC_GAPS.format(acc=acc, meal=ml), p)
    return {"meta": {"from": a.isoformat(), "to": b.isoformat(), "meal": meal, "notes": notes},
            "account_id": int(account_id), **ac.account_detail(rows, gaps)}

