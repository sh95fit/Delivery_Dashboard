"""P7-0 매출 분석 스냅샷 저장·채우기 (ANALYTICS.md 3장).

- 원천 = day_cache.get_day() (build_day 결과). 운영 DB는 SELECT만 (주소·환불 행)
- 오늘·어제는 저장하지 않음 → 화면에서 실시간 계산
- 최근 REFRESH_DAYS일은 하루 1번 다시 저장 (늦은 환불 반영), day_cache.VERSION이 바뀌면 다시 저장
- 별도 작업 프로세스 없음: 조회할 때 필요한 날짜만 채움(ensure_range) + 수동 채우기
    python -m app.services.revenue_facts_service 2026-08-01 2026-12-02 [--force]
"""
from __future__ import annotations

import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from sqlalchemy import bindparam, text

from app.database import get_dash_engine, get_engine
from app.services import dash_db, day_aggregate, day_cache
from app.services import revenue_facts_calc as calc
from app.services.day_aggregate import KST, QUERY_IDS

logger = logging.getLogger("revenue_facts")

REFRESH_DAYS = day_cache.ARCHIVE_DAYS     # 35일 — 환불 등록은 배송 후 최대 +8일 (2026-08~12 조회)
LIVE_DAYS = 2                             # 오늘·어제는 저장 안 함
MAX_DAYS = 400
PARALLEL = 4

SQL_ADDR = "SELECT id, account_id, street_address FROM addresses WHERE id IN :ids"

# build_day SQL_ORDER_LINES와 같은 조건 (삭제 제외 · 라인업 상품 · total_amount)
SQL_REFUNDS = """
SELECT od.id AS detail_id, o.id AS order_id, o.account_id, o.address_id, o.delivery_id, o.source,
       od.product_id, od.quantity AS qty, od.total_amount AS amount, od.memo, od.created_at
FROM orders o
JOIN `order-details` od
  ON od.order_id = o.id
 AND od.deleted_at IS NULL
 AND od.is_refund = 1
 AND od.product_id IN :lineups
WHERE o.delivery_date = :d
  AND o.deleted_at IS NULL
"""

SQL_UPSERT_DAY = """
INSERT INTO fact_day (work_date, mode, cache_version, stops, meals, gross_revenue, refund_amount,
                      net_revenue, internal_net, cancel_loss, refund_rows, refund_diff, totals, by_lineup, saved_at)
VALUES (:d, :mode, :ver, :stops, :meals, :gross, :refund, :net, :internal, :cancel, :rrows, :rdiff,
        CAST(:totals AS JSONB), CAST(:by_lineup AS JSONB), NOW())
ON CONFLICT (work_date) DO UPDATE SET
    mode = EXCLUDED.mode, cache_version = EXCLUDED.cache_version, stops = EXCLUDED.stops,
    meals = EXCLUDED.meals, gross_revenue = EXCLUDED.gross_revenue, refund_amount = EXCLUDED.refund_amount,
    net_revenue = EXCLUDED.net_revenue, internal_net = EXCLUDED.internal_net, cancel_loss = EXCLUDED.cancel_loss,
    refund_rows = EXCLUDED.refund_rows, refund_diff = EXCLUDED.refund_diff,
    totals = EXCLUDED.totals, by_lineup = EXCLUDED.by_lineup, saved_at = NOW()
"""

SQL_INS_STOP = """
INSERT INTO fact_stop_day (work_date, stop_key, meal, manager_id, manager_name, address_id, account_id,
    address_name, sido, gu, lat, lng, is_internal, cancelled, delivered, meals, lunch_meals, dinner_meals,
    refund_qty, gross_revenue, refund_amount, net_revenue, internal_net, cancel_loss, lineups)
VALUES (:d, :stop_key, :meal, :manager_id, :manager_name, :address_id, :account_id,
    :address_name, :sido, :gu, :lat, :lng, :is_internal, :cancelled, :delivered, :meals, :lunch_meals, :dinner_meals,
    :refund_qty, :gross_revenue, :refund_amount, :net_revenue, :internal_net, :cancel_loss, CAST(:lineups AS JSONB))
"""

SQL_INS_REFUND = """
INSERT INTO fact_refund (work_date, detail_id, order_id, account_id, address_id, delivery_id, source,
    product_id, qty, amount_vat, amount_ex, memo, is_internal, created_raw)
VALUES (:d, :detail_id, :order_id, :account_id, :address_id, :delivery_id, :source,
    :product_id, :qty, :amount_vat, :amount_ex, :memo, :is_internal, :created_raw)
"""


def _addr_meta(conn, ids: set[int]) -> dict[int, dict]:
    if not ids:
        return {}
    rows = conn.execute(text(SQL_ADDR).bindparams(bindparam("ids", expanding=True)),
                        {"ids": sorted(ids)}).mappings().all()
    return {int(r["id"]): dict(r) for r in rows}


def _refund_raw(conn, d: date) -> list[dict]:
    rows = conn.execute(text(SQL_REFUNDS).bindparams(bindparam("lineups", expanding=True)),
                        {"d": d, "lineups": list(QUERY_IDS)}).mappings().all()
    return [dict(r) for r in rows]


def save_day(d: date, now: datetime | None = None) -> dict:
    """하루 스냅샷을 통째로 다시 저장 (지우고 넣기, 한 트랜잭션)."""
    now = now or datetime.now(KST)
    agg = day_cache.get_day(d, now)
    aids = {int(s["address_id"]) for s in agg.get("stops") or [] if s.get("address_id") is not None}
    with get_engine().connect() as conn:
        meta = _addr_meta(conn, aids)
        raw = _refund_raw(conn, d)
    stops = calc.stop_rows(agg, meta)
    refunds = calc.refund_rows(raw, day_aggregate.internal_targets())
    t = agg["totals"]
    diff = calc.refund_diff(refunds, t)

    with get_dash_engine().begin() as conn:
        conn.execute(text("DELETE FROM fact_stop_day WHERE work_date = :d"), {"d": d})
        conn.execute(text("DELETE FROM fact_refund WHERE work_date = :d"), {"d": d})
        conn.execute(text(SQL_UPSERT_DAY), {
            "d": d, "mode": agg["mode"], "ver": day_cache.VERSION,
            "stops": int(t.get("stops") or 0), "meals": int(t.get("meals") or 0),
            "gross": int(t.get("gross_revenue") or 0), "refund": int(t.get("refund_amount") or 0),
            "net": int(t.get("net_revenue") or 0), "internal": int(t.get("internal_net") or 0),
            "cancel": int(t.get("cancel_loss") or 0), "rrows": len(refunds), "rdiff": diff,
            "totals": json.dumps(t, ensure_ascii=False, default=str),
            "by_lineup": json.dumps(agg.get("by_lineup") or {}, ensure_ascii=False, default=str),
        })
        if stops:
            conn.execute(text(SQL_INS_STOP), [
                {**s, "d": d, "lineups": json.dumps(s["lineups"], ensure_ascii=False, default=str)} for s in stops])
        if refunds:
            conn.execute(text(SQL_INS_REFUND), [{**r, "d": d} for r in refunds])

    if not calc.diff_ok(diff, len(refunds)):
        logger.warning("환불 합계 차이 %s: %s원 (행 %s개)", d, diff, len(refunds))
    return {"date": d.isoformat(), "mode": agg["mode"], "stops": len(stops), "refunds": len(refunds), "refund_diff": diff}


def ensure_range(frm: date, to: date, now: datetime | None = None, force: bool = False) -> dict:
    """frm~to 중 저장이 필요한 날짜만 저장. 오늘·어제는 건너뜀(실시간)."""
    if to < frm:
        raise ValueError("조회 종료일이 시작일보다 빠릅니다")
    if (to - frm).days + 1 > MAX_DAYS:
        raise ValueError(f"조회 기간은 {MAX_DAYS}일 이내로 지정하세요")
    now = now or datetime.now(KST)
    today = now.date()
    last = min(to, today - timedelta(days=LIVE_DAYS))
    live = [(frm + timedelta(days=i)).isoformat() for i in range((to - frm).days + 1)
            if frm + timedelta(days=i) > last]
    if last < frm:
        return {"saved": [], "failed": [], "live": live}

    have = {r["work_date"]: r for r in dash_db.rows(
        "SELECT work_date, cache_version, saved_at FROM fact_day WHERE work_date BETWEEN :a AND :b",
        {"a": frm, "b": last})}
    days = [frm + timedelta(days=i) for i in range((last - frm).days + 1)]
    need = days if force else [d for d in days
                               if calc.needs_save(d, have.get(d), today, day_cache.VERSION, REFRESH_DAYS)]

    saved, failed = [], []

    def run(d: date):
        try:
            return d, save_day(d, now), None
        except Exception as exc:  # noqa: BLE001 - 하루 실패가 나머지를 막지 않게
            logger.exception("스냅샷 저장 실패 %s", d)
            return d, None, str(exc)

    with ThreadPoolExecutor(max_workers=PARALLEL) as ex:
        for d, res, err in ex.map(run, need):
            (saved.append(res) if res else failed.append({"date": d.isoformat(), "error": err}))
    return {"saved": saved, "failed": failed, "live": live}


def load_rules() -> list:
    """환불 분류 규칙. 테이블이 비어 있으면 기본 규칙으로 채운다."""
    rows = dash_db.rows("SELECT priority, pattern, major, minor, active FROM refund_reason_rules ORDER BY priority")
    if not rows:
        with get_dash_engine().begin() as conn:
            conn.execute(text("""INSERT INTO refund_reason_rules (priority, pattern, major, minor)
                VALUES (:priority, :pattern, :major, :minor) ON CONFLICT (priority) DO NOTHING"""),
                [dict(r) for r in calc.DEFAULT_RULES])
        rows = [dict(r, active=True) for r in calc.DEFAULT_RULES]
    return calc.compile_rules(rows)


def refund_summary(frm: date, to: date) -> dict:
    rows = dash_db.rows("""SELECT memo, qty, amount_vat, amount_ex FROM fact_refund
        WHERE work_date BETWEEN :a AND :b AND NOT is_internal""", {"a": frm, "b": to})
    return calc.summarize_refunds(rows, load_rules())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    a = date.fromisoformat(args[0])
    b = date.fromisoformat(args[1]) if len(args) > 1 else a
    res = ensure_range(a, b, force="--force" in sys.argv)
    bad = [s for s in res["saved"] if not calc.diff_ok(s["refund_diff"], s["refunds"])]
    print(f"저장 {len(res['saved'])}일 / 실패 {len(res['failed'])}일 / 실시간(저장 안 함) {len(res['live'])}일")
    print("실패:", res["failed"])
    print("환불 합계 차이가 큰 날:", [(s["date"], s["refund_diff"], s["refunds"]) for s in bad])
    print("환불 분류:")
    for minor, v in sorted(refund_summary(a, b).items(), key=lambda kv: -kv[1]["amount_vat"]):
        print(f"  {v['major']} / {minor}: {v['n']}건 {v['qty']}개 {v['amount_vat']:,}원(부가세 포함)")
