"""[P8-0b-2c] 비용 배분 저장 (fact_cost_stop) — 기준 ROADMAP.md 2장, 계산 = cost_alloc_calc.

- 비용 = logistics_service.cost_view(cells_out=True), fact_cost_day와 같은 범위(cost_facts_calc.save_range)
- 배송 건 = fact_stop_day (오늘은 스냅샷 없음 → 어제까지), 경로 = route_legs, 복귀 = route_returns
- 처리 시간 추정 = 그 달 마지막 저장일 기준 최근 90일 관측 (배송 건 1개·다른 좌표·간격 30초 이상·0~20분)
- 한 칸이라도 합계가 다르면 그 달 저장 안 함. 저장 = 그 달 줄 지우고 새로 넣기
    python -m app.services.cost_alloc_service 2026-09 2026-12
"""
from __future__ import annotations

import json
import logging
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median

from sqlalchemy import text

from app.database import get_dash_engine
from app.services import cost_alloc_calc as ca
from app.services import cost_facts_calc as cc
from app.services import dash_db
from app.services import logistics_service as ls
from app.services import route_leg_service as rls
from app.services import route_return_calc as rrc
from app.services.manager_service import today

logger = logging.getLogger("cost_alloc")

LIVE_DAYS = 1   # [P8-b-2a-1] 오늘만 제외
EST_DAYS = 90
ANALYSIS_FROM = date(2026, 9, 1)
MAX_OBS_MS = 20 * 60_000

SQL_STOPS = """SELECT work_date, manager_id, stop_key, account_id, address_id, meal, is_internal, cancelled, meals
FROM fact_stop_day WHERE work_date BETWEEN :a AND :b AND manager_id IS NOT NULL"""
SQL_LEGS = """SELECT route_date, manager_id, seq, from_lat, from_lng, to_lat, to_lng, to_stop_ids, delivered_at,
       status, distance_m, duration_ms
FROM route_legs WHERE route_date BETWEEN :a AND :b ORDER BY route_date, manager_id, seq"""
SQL_OBS = """WITH l AS (
  SELECT route_date, manager_id, seq, status, duration_ms, to_stop_ids, delivered_at,
         LAG(delivered_at) OVER (PARTITION BY route_date, manager_id ORDER BY seq) AS prev_at
  FROM route_legs WHERE route_date BETWEEN :a AND :b)
SELECT s.address_id, s.meals, EXTRACT(EPOCH FROM (l.delivered_at - l.prev_at)) * 1000 - l.duration_ms AS r_ms
FROM l JOIN fact_stop_day s ON s.work_date = l.route_date AND s.stop_key = l.to_stop_ids[1]
WHERE cardinality(l.to_stop_ids) = 1 AND l.status <> 'same' AND l.prev_at IS NOT NULL AND l.delivered_at IS NOT NULL
  AND l.delivered_at - l.prev_at >= INTERVAL '30 seconds'"""
SQL_RET = "SELECT from_key, status, distance_m, duration_ms FROM route_returns WHERE origin_key = :o"

COLS = ("work_date", "manager_key", "line_no", "row_kind", "extra_kind", "stop_key", "prev_stop_key", "ref_stop_key",
        "cluster_id", "cluster_size", "account_id", "address_id", "meal", "is_internal",
        "drive_ms", "dwell_ms", "extra_ms", "entry_ms", "dist_m", "entry_m", "flags") + cc.COST_KEYS + ("cost_total",)
_INS = text(f"INSERT INTO fact_cost_stop ({', '.join(COLS)}) VALUES ({', '.join(':' + c for c in COLS)})")
_DEL = text("DELETE FROM fact_cost_stop WHERE work_date BETWEEN :a AND :b")
_MON = text("""UPDATE fact_cost_month SET alloc_version = :v, alloc_saved_at = NOW(), alloc_issues = CAST(:i AS JSONB)
WHERE month = :m""")


def estimates(end: date) -> tuple[dict, dict]:
    """(배송지별 (중앙값 분, 관측 수), 식수 구간별 중앙값 분)."""
    by_addr, by_bucket = defaultdict(list), defaultdict(list)
    for r in dash_db.rows(SQL_OBS, {"a": end - timedelta(days=EST_DAYS - 1), "b": end}):
        v = float(r["r_ms"] or 0)
        if not 0 < v <= MAX_OBS_MS:
            continue
        m = v / 60_000
        if r["address_id"] is not None:
            by_addr[r["address_id"]].append(m)
        by_bucket[ca.meal_bucket(r["meals"])].append(m)
    return ({a: (median(v), len(v)) for a, v in by_addr.items()},
            {b: median(v) for b, v in by_bucket.items()})


def build_month(first) -> dict:
    first = cc.month_first(first)
    rng = cc.save_range(first, today())
    if rng is None:
        return {"month": first.isoformat(), "skipped": "미래 달"}
    a, b = rng
    upto = min(b, today() - timedelta(days=LIVE_DAYS))
    if upto < a:
        return {"month": first.isoformat(), "skipped": "저장 가능한 날짜 없음 (오늘 제외)"}
    view = ls.cost_view(a, b, cells_out=True)
    origin = rls._origin()
    returns = {r["from_key"]: r for r in dash_db.rows(SQL_RET, {"o": rrc.point_key(origin["lat"], origin["lng"])})}
    stops, legs = defaultdict(list), defaultdict(list)
    for s in dash_db.rows(SQL_STOPS, {"a": a, "b": upto}):
        stops[(s["work_date"], int(s["manager_id"]))].append(s)
    for lg in dash_db.rows(SQL_LEGS, {"a": a, "b": upto}):
        legs[(lg["route_date"], int(lg["manager_id"]))].append(lg)
    stat, bmed = estimates(upto)

    rows, issues, used, cost = [], [], set(), 0
    for c in view["cells"]:
        d = date.fromisoformat(c["date"])
        if d > upto:
            continue
        mk = cc.NO_MANAGER if c["manager_id"] is None else int(c["manager_id"])
        st = stops.get((d, mk), [])
        used.add((d, mk))
        est = {str(s["stop_key"]): ca.dwell_est_ms(s.get("meals"), stat.get(s.get("address_id")), bmed) for s in st}
        out = ca.allocate(d, mk, c, st, legs.get((d, mk), []), origin, returns, est)
        diff = ca.check(out, c)
        if diff:
            issues.append({"date": c["date"], "manager_id": mk, "diff": diff})
        cost += sum(int(c.get(k) or 0) for k in cc.COST_KEYS)
        rows.extend(out)
    orphan = sum(len(v) for k, v in stops.items() if k not in used)
    return {"month": first.isoformat(), "from": a, "to": upto, "rows": rows, "issues": issues,
            "cost_total": cost, "orphan_stops": orphan, "bucket_med": {k: round(v, 1) for k, v in sorted(bmed.items())}}


def summary(r: dict) -> dict:
    rows = r["rows"]
    ex = Counter()
    for x in rows:
        if x["row_kind"] == "extra":
            ex[x["extra_kind"]] += x["cost_total"]
    fl = Counter(f for x in rows if x["row_kind"] == "stop" for f in x["flags"])
    stop_cost = sum(x["cost_total"] for x in rows if x["row_kind"] == "stop")
    return {"month": r["month"], "to": r["to"].isoformat(), "cost_total": r["cost_total"],
            "alloc_total": sum(x["cost_total"] for x in rows), "stop_cost": stop_cost, "extras": dict(ex),
            "stops": sum(1 for x in rows if x["row_kind"] == "stop"), "flags": dict(fl),
            "issues": len(r["issues"]), "orphan_stops": r["orphan_stops"], "bucket_med": r["bucket_med"]}


def save_month(first) -> dict:
    r = build_month(first)
    if "skipped" in r:
        return r
    s = summary(r)
    if r["issues"]:
        s["error"] = "합계 불일치 — 저장 안 함"
        s["issue_examples"] = r["issues"][:5]
        return s
    with get_dash_engine().begin() as conn:
        conn.execute(_DEL, {"a": r["from"], "b": r["to"]})
        if r["rows"]:
            conn.execute(_INS, [{k: x[k] for k in COLS} for x in r["rows"]])
        conn.execute(_MON, {"v": ca.VERSION, "m": cc.month_first(r["from"]),
                            "i": json.dumps({"orphan_stops": r["orphan_stops"], "flags": s["flags"]}, ensure_ascii=False)})
    s["saved"] = True
    return s


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    a = args[0] if args else ANALYSIS_FROM.isoformat()[:7]
    b = args[1] if len(args) > 1 else today().isoformat()[:7]
    for m in cc.months_between(a, b):
        try:
            print(save_month(m))
        except Exception as e:  # noqa: BLE001
            logger.exception("배분 저장 실패 %s", m)
            print({"month": m.isoformat(), "error": str(e)})
