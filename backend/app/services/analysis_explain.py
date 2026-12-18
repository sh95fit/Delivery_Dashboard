"""[P8-a-20] 매출·비용 분석 산출 상세 — 금액은 분석 화면(analysis_service._load · analysis_calc) 그대로. SELECT만."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from app.services import analysis_calc as ac
from app.services import analysis_explain_calc as ec
from app.services import analysis_service as an
from app.services import calendar_service, dash_db
from app.services import sales_calc as calc
from app.services import sales_service as ss
from app.services.day_aggregate import KST

logger = logging.getLogger(__name__)
_SUM = ("SUM(labor) AS labor, SUM(labor_est) AS labor_est, SUM(ot_expected) AS ot_expected, SUM(extras) AS extras, "
        "SUM(vat) AS vat, SUM(vehicle) AS vehicle, SUM(fuel) AS fuel, SUM(fuel_est) AS fuel_est, "
        "SUM(incentive) AS incentive, SUM(cost_total) AS cost_total")
SQL_KIND = ("SELECT CASE WHEN row_kind='stop' THEN 'stop' ELSE 'extra' END AS row_kind, "
            "CASE WHEN row_kind='stop' THEN NULL ELSE extra_kind END AS extra_kind, COUNT(*) AS n, " + _SUM +
            " FROM fact_cost_stop WHERE work_date BETWEEN :a AND :b GROUP BY 1, 2")
SQL_MONTH = ("SELECT to_char(work_date, 'YYYY-MM') AS month, "
             "SUM(CASE WHEN row_kind='stop' THEN 1 ELSE 0 END) AS stop_n, "
             "SUM(CASE WHEN extra_kind='prep' THEN 1 ELSE 0 END) AS prep_n, "
             "SUM(CASE WHEN extra_kind='after_return' THEN 1 ELSE 0 END) AS after_n, " + _SUM +
             " FROM fact_cost_stop WHERE work_date BETWEEN :a AND :b GROUP BY 1 ORDER BY 1")
SQL_NODEL = ("SELECT manager_key, COUNT(DISTINCT work_date) AS days, SUM(cost_total) AS cost, SUM(labor_est) AS est "
             "FROM fact_cost_stop WHERE extra_kind='no_delivery' AND work_date BETWEEN :a AND :b "
             "GROUP BY 1 ORDER BY 3 DESC")
SQL_DAYCOST = ("SELECT work_date, SUM(cost_total) AS c FROM fact_cost_day WHERE work_date BETWEEN :a AND :b "
               "GROUP BY 1 ORDER BY 1")


def _name(names: dict, k) -> str:
    k = ac._key(k)
    return names.get(k) or ("계정 없음" if k == ac.NO_KEY else f"계정 {k}")


def _recent(b: date, to: date, now: datetime) -> dict | None:
    """비용 배분 전 최근 날짜 (분석 기간 다음 날 ~ min(조회 종료, 오늘)) — 참고만, 합계·순위 제외."""
    r1, r2 = b + timedelta(days=1), min(to, now.date())
    if r1 > r2:
        return None
    days = [{"date": ac._iso(r["work_date"]), "cost": int(r["c"] or 0)}
            for r in dash_db.rows(SQL_DAYCOST, {"a": r1, "b": r2})]
    out = {"from": r1.isoformat(), "to": r2.isoformat(), "days": days,
           "cost": sum(d["cost"] for d in days), "net_revenue": None, "cost_rate": None}
    try:
        cur = ss.load(r1, r2, now)
        rev = calc.totals(calc.pick_meal(cur["stops"], "all"), r1, r2, calendar_service.open_checker(r1, r2))
        out["net_revenue"] = int(rev.get("net_revenue") or 0)
        out["cost_rate"] = ac.ratio(out["cost"], out["net_revenue"])
    except Exception:  # noqa: BLE001 - 참고 카드라 매출 실패는 비워 둠
        logger.exception("최근 날짜 매출 조회 실패 (분석 산출 상세)")
    return out


def _gaps(a: date, b: date) -> list[dict]:
    """[P8-a-20b] 인센티브 참고 기준이 직전 달에 있어도 잡히게 직전 달부터 읽고, 조회 달 경고만 돌려줌."""
    prev = (a.replace(day=1) - timedelta(days=1)).replace(day=1)
    first = a.strftime("%Y-%m")
    return [g for g in ec.month_gaps(dash_db.rows(SQL_MONTH, {"a": prev, "b": b})) if g["month"] >= first]


def explain(frm: date, to: date) -> dict:
    x = an._load(frm, to, "all")
    a, b, now = x["a"], x["b"], datetime.now(KST)
    p = {"a": a, "b": b}
    mat = ec.matrix(dash_db.rows(SQL_KIND, p))
    mv = ec.moved(mat, x["alloc"])
    rc = ec.reclassed(x["alloc"])   # [P8-a-21]
    cs = ac.cost_summary(x["alloc"], "all", x["shares"], x["unalloc"])
    day_total = sum(int(r.get("cost_total") or 0) for r in x["cost_day"])
    names = {ac._key(r.get("manager_key")): r.get("manager_name") for r in x["cost_day"] if r.get("manager_name")}
    pr = (dash_db.rows(an.SQL_PROXY, p) or [{}])[0]
    return {
        "meta": {"from": a.isoformat(), "to": b.isoformat(), "asked_from": frm.isoformat(), "asked_to": to.isoformat(),
                 "last": (now.date() - timedelta(days=ac.COST_LAG_DAYS)).isoformat(), "cap": ac.OPS_CAP,
                 "notes": x["notes"]},
        "summary": {"cost": day_total, "direct": cs["direct"], "ops": cs["ops"], "exc": cs["exc"],
                    "ops_unalloc": cs["ops_unalloc"], "moved": sum(mv.values())},
        "matrix": mat,
        "moved": [{"kind": k, "label": ac.EXTRA_LABEL.get(k, k), "cost": v} for k, v in mv.items()],
        "kinds": cs["kinds"],
        "caps": ec.cap_list(x["alloc"], names),
        "unalloc": [{"key": k, "name": _name(names, k), "cost": sum(per.values()),
                     "kinds": [{"kind": kk, "label": ac.EXTRA_LABEL.get(kk, kk), "cost": v} for kk, v in per.items()]}
                    for k, per in x["unalloc"].items()],
        "no_delivery": [{"key": ac._key(r["manager_key"]), "name": _name(names, r["manager_key"]),
                         "days": int(r["days"] or 0), "cost": int(r["cost"] or 0), "est": int(r["est"] or 0)}
                        for r in dash_db.rows(SQL_NODEL, p)],
        "gaps": _gaps(a, b),
        "recent": _recent(b, to, now),
        "excluded": {"fuel_proxy": int(pr.get("p") or 0), "fuel_plan": int(pr.get("q") or 0)},
        "reclass": rc,
        "checks": ec.checks(mat, mv, cs, day_total, sum(r["cost"] for r in rc if r["shift"])),
    }
