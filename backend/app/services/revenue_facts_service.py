"""P7-0 매출 분석 스냅샷 저장·채우기 (ANALYTICS.md 3장).

- 원천 = day_cache.get_day() (build_day 결과). 운영 DB는 SELECT만 (주소·환불 행)
- 오늘은 저장하지 않음 → 화면에서 실시간 계산 (어제는 새벽 작업이 저장) [P8-b-2a-1]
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
from app.services import price_kind as pk            # [P7-2b-2]
from app.services import sale_line_calc as slc
from app.services.day_aggregate import KST, QUERY_IDS

logger = logging.getLogger("revenue_facts")

REFRESH_DAYS = day_cache.ARCHIVE_DAYS     # 35일 — 환불 등록은 배송 후 최대 +8일 (2026-08~12 조회)
LIVE_DAYS = 1                             # [P8-b-2a-1] 오늘만 저장 안 함 (어제 = 새벽 저장 · 35일간 매일 다시 저장)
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


def build_facts(d: date, now: datetime) -> tuple[dict, list[dict], list[dict]]:
    """[P7-1c] 하루 스냅샷 행 만들기 (저장 안 함) — save_day와 live_day가 같이 씀."""
    agg = day_cache.get_day(d, now)
    aids = {int(s["address_id"]) for s in agg.get("stops") or [] if s.get("address_id") is not None}
    with get_engine().connect() as conn:
        meta = _addr_meta(conn, aids)
        raw = _refund_raw(conn, d)
    return agg, calc.stop_rows(agg, meta), calc.refund_rows(raw, day_aggregate.internal_targets())


def save_day(d: date, now: datetime | None = None, ctx: dict | None = None) -> dict:
    """하루 스냅샷을 통째로 다시 저장 (지우고 넣기, 한 트랜잭션)."""
    now = now or datetime.now(KST)
    agg, stops, refunds = build_facts(d, now)
    t = agg["totals"]
    diff = calc.refund_diff(refunds, t)
    lines, lines_diff = build_lines(d, ctx or price_ctx(log=False))     # [P7-2b-2] 판매된 모든 상품 행

    with get_dash_engine().begin() as conn:
        conn.execute(text("DELETE FROM fact_stop_day WHERE work_date = :d"), {"d": d})
        conn.execute(text("DELETE FROM fact_refund WHERE work_date = :d"), {"d": d})
        conn.execute(text("DELETE FROM fact_sale_line WHERE work_date = :d"), {"d": d})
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
        if lines:
            conn.execute(text(SQL_INS_LINE), [{**r, "d": d} for r in lines])
        conn.execute(text("UPDATE fact_day SET lines_diff = :x WHERE work_date = :d"), {"x": lines_diff, "d": d})

    if not calc.diff_ok(diff, len(refunds)):
        logger.warning("환불 합계 차이 %s: %s원 (행 %s개)", d, diff, len(refunds))
    return {"date": d.isoformat(), "mode": agg["mode"], "stops": len(stops), "refunds": len(refunds), "refund_diff": diff,
            "lines": len(lines), "lines_diff": lines_diff,
            "adjust": sum(l["amount_vat"] for l in lines if l["kind"] == slc.ADJUST_KIND)}   # [P7-2d]


def live_day(d: date, now: datetime | None = None) -> dict:
    """[P7-1c] 저장하지 않는 날(오늘) — 저장할 때와 같은 행을 메모리에서 만든다 (직원식 환불 제외)."""
    now = now or datetime.now(KST)
    agg, stops, refunds = build_facts(d, now)
    return {"mode": agg["mode"], "totals": agg["totals"],
            "stops": [{**s, "work_date": d} for s in stops],
            "refunds": [{**r, "work_date": d} for r in refunds if not r["is_internal"]]}


def ensure_range(frm: date, to: date, now: datetime | None = None, force: bool = False,
                 limit: int | None = None) -> dict:
    """frm~to 중 저장이 필요한 날짜만 저장. 오늘은 건너뜀(실시간).
    limit = 한 번에 저장할 최대 일수(최근 날짜부터). 남은 날짜는 pending으로 돌려줌."""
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
        return {"saved": [], "failed": [], "live": live, "pending": []}

    have = {r["work_date"]: r for r in dash_db.rows(
        "SELECT work_date, cache_version, saved_at, lines_diff FROM fact_day WHERE work_date BETWEEN :a AND :b",  # [P7-2c-0]
        {"a": frm, "b": last})}
    days = [frm + timedelta(days=i) for i in range((last - frm).days + 1)]
    need = days if force else [d for d in days
                               if calc.needs_save(d, have.get(d), today, day_cache.VERSION, REFRESH_DAYS)]

    pending: list[str] = []
    if limit is not None and len(need) > limit:      # [P7-1c] 화면 조회가 오래 걸리지 않게 — 나머지는 다음 조회 때
        pending = [d.isoformat() for d in need[:-limit]]
        need = need[-limit:]

    saved, failed = [], []
    ctx = price_ctx() if need else None     # [P7-2b-2] 계약·가격 규칙 1번만 읽음 + 계약 단가 변경 기록

    def run(d: date):
        try:
            return d, save_day(d, now, ctx), None
        except Exception as exc:  # noqa: BLE001 - 하루 실패가 나머지를 막지 않게
            logger.exception("스냅샷 저장 실패 %s", d)
            return d, None, str(exc)

    with ThreadPoolExecutor(max_workers=PARALLEL) as ex:
        for d, res, err in ex.map(run, need):
            (saved.append(res) if res else failed.append({"date": d.isoformat(), "error": err}))
    return {"saved": saved, "failed": failed, "live": live, "pending": pending}


# ---------------------------------------------------------------- [P8-0c-3] 오래된 저장일 재확인
SQL_ORDER_DAYS = ("SELECT delivery_date AS d, COALESCE(SUM(total_amount), 0) AS t FROM orders "
                  "WHERE delivery_date BETWEEN :a AND :b AND deleted_at IS NULL GROUP BY delivery_date")
SQL_LINE_DAYS = ("SELECT work_date AS d, COALESCE(SUM(CASE WHEN is_refund::int = 1 THEN -amount_vat ELSE amount_vat END), 0) AS t "
                 "FROM fact_sale_line WHERE work_date BETWEEN :a AND :b GROUP BY work_date")
RECHECK_DAYS = 400
RECHECK_LIMIT = 31


def recheck_old(now: datetime | None = None, limit: int = RECHECK_LIMIT, dry_run: bool = False) -> dict:
    """[P8-0c-3] REFRESH_DAYS보다 오래된 저장일 — 운영 DB 주문 합계와 저장된 상품 행 합계가 다르면 그날 다시 저장.
    뒤늦은 환불·주문 수정·삭제가 매출 관리·분석 저장본에 반영되게 (세금계산서 대사). 배송 담당만 바뀐 경우는 감지 못 함."""
    from app.services import facts_schedule as fs
    now = now or datetime.now(KST)
    today = now.date()
    a, b = today - timedelta(days=RECHECK_DAYS), today - timedelta(days=REFRESH_DAYS + 1)

    def k(v):
        return date.fromisoformat(str(v)[:10])

    with get_engine().connect() as conn:
        src = {k(r["d"]): int(r["t"] or 0) for r in conn.execute(text(SQL_ORDER_DAYS), {"a": a, "b": b}).mappings()}
    have = [k(r["work_date"]) for r in dash_db.rows(
        "SELECT work_date FROM fact_day WHERE work_date BETWEEN :a AND :b", {"a": a, "b": b})]
    saved = {k(r["d"]): int(r["t"] or 0) for r in dash_db.rows(SQL_LINE_DAYS, {"a": a, "b": b})}
    diff = fs.stale_days(have, src, saved)
    out = {"from": a.isoformat(), "to": b.isoformat(), "checked": len(have),
           "diff": [(d.isoformat(), src.get(d, 0) - saved.get(d, 0)) for d in diff],
           "saved": [], "failed": [], "pending": max(len(diff) - limit, 0)}
    if dry_run or not diff:
        return out
    ctx = price_ctx(log=False)
    for d in diff[:limit]:
        try:
            r = save_day(d, now, ctx)
            out["saved"].append((r["date"], r["lines_diff"]))
        except Exception as e:  # noqa: BLE001
            logger.exception("매출 재확인 저장 실패 %s", d)
            out["failed"].append({"date": d.isoformat(), "error": str(e)})
    return out


# ---------------------------------------------------------------- [P7-2b-2] 판매된 모든 상품 행 + 가격 유형
# 라인업 외 상품(곱빼기·프레시밀 v1/v2·액티비아·기타)까지. 판매 − 환불 합계 = orders.total_amount (13개월 검증)
SQL_SALE_LINES = """
SELECT od.id AS detail_id, o.id AS order_id, o.account_id, o.address_id, o.delivery_id, o.source,
       o.meal_type AS order_meal, od.product_id, p.name AS product_name, p.price AS base_price,
       od.is_refund, od.price, od.quantity AS qty, od.total_amount AS amount
FROM orders o
JOIN `order-details` od ON od.order_id = o.id AND od.deleted_at IS NULL
LEFT JOIN products p ON p.id = od.product_id
WHERE o.delivery_date = :d
  AND o.deleted_at IS NULL
"""
SQL_DELIVERY_MEAL = "SELECT id, meal_type, status FROM delivery WHERE date = :d AND deleted_at IS NULL"
SQL_ORDER_TOTAL = "SELECT COALESCE(SUM(total_amount), 0) FROM orders WHERE delivery_date = :d AND deleted_at IS NULL"
SQL_ORDERS_DAY = ("SELECT id, account_id, address_id, delivery_id, source, meal_type AS order_meal, total_amount "
                  "FROM orders WHERE delivery_date = :d AND deleted_at IS NULL")   # [P7-2d] 주문별 합계
SQL_POLICIES = "SELECT id, account_id, product_id, price, block, updated_at FROM account_product_policy"
SQL_REPEAT = """
SELECT COUNT(*)
FROM orders o
JOIN `order-details` od ON od.order_id = o.id AND od.deleted_at IS NULL AND od.is_refund = 0
WHERE o.deleted_at IS NULL AND o.account_id = :a AND od.product_id IN :pids
  AND od.price = :p AND o.delivery_date < :upd
"""
SQL_RULES = "SELECT id, name, mode, value, product_ids, sort, active FROM price_rules ORDER BY sort, id"
SQL_POLICY_LAST = """
SELECT DISTINCT ON (policy_id) policy_id, account_id, product_id, price, block, change
FROM policy_price_log ORDER BY policy_id, id DESC
"""
SQL_POLICY_LOG = """
INSERT INTO policy_price_log (policy_id, account_id, product_id, price, block, change, src_updated_at)
VALUES (:policy_id, :account_id, :product_id, :price, :block, :change, :src_updated_at)
"""
SQL_INS_LINE = """
INSERT INTO fact_sale_line (work_date, detail_id, order_id, account_id, address_id, delivery_id, source,
    product_id, product_name, lineup, meal, route_meal, is_refund, is_internal, cancelled,
    qty, price, base_price, kind, rule_id, amount_vat, amount_ex, impact_vat, impact_ex)
VALUES (:d, :detail_id, :order_id, :account_id, :address_id, :delivery_id, :source,
    :product_id, :product_name, :lineup, :meal, :route_meal, :is_refund, :is_internal, :cancelled,
    :qty, :price, :base_price, :kind, :rule_id, :amount_vat, :amount_ex, :impact_vat, :impact_ex)
"""


def record_policy_changes(pol_rows: list[dict]) -> int:
    """계약 단가 현재값을 마지막 기록과 비교해 바뀐 것만 남긴다 (운영 DB에 이력 표가 없음)."""
    last = {int(r["policy_id"]): r for r in dash_db.rows(SQL_POLICY_LAST)}
    ins = slc.policy_changes(pol_rows, last)
    if ins:
        with get_dash_engine().begin() as conn:
            conn.execute(text(SQL_POLICY_LOG), ins)
    return len(ins)


def price_ctx(log: bool = True) -> dict:
    """가격 유형 판정 재료 (계약 단가 · 가격 규칙). log=True면 계약 단가 변경도 기록."""
    with get_engine().connect() as conn:
        pol_rows = [dict(r) for r in conn.execute(text(SQL_POLICIES)).mappings()]
    if log:
        try:
            record_policy_changes(pol_rows)
        except Exception:  # noqa: BLE001 - 기록 실패가 저장을 막지 않게
            logger.exception("계약 단가 변경 기록 실패")
    return {"policies": slc.policy_map(pol_rows), "rules": dash_db.rows(SQL_RULES)}


def build_lines(d: date, ctx: dict, targets: dict | None = None) -> tuple[list[dict], int]:
    """하루 전 상품 행 + 가격 유형. 반환 = (행, 상품 행 합계 − 주문 합계). 운영 DB SELECT만."""
    targets = targets if targets is not None else day_aggregate.internal_targets()
    with get_engine().connect() as conn:
        raw = [dict(r) for r in conn.execute(text(SQL_SALE_LINES), {"d": d}).mappings()]
        dmap = {str(r["id"]): r for r in conn.execute(text(SQL_DELIVERY_MEAL), {"d": d}).mappings()}
        orders = [dict(r) for r in conn.execute(text(SQL_ORDERS_DAY), {"d": d}).mappings()]   # [P7-2d]
        order_total = sum(int(o.get("total_amount") or 0) for o in orders)
        for r in raw:
            dv = dmap.get(str(r["delivery_id"])) if r.get("delivery_id") is not None else None
            r["delivery_meal"] = dv["meal_type"] if dv else None
            r["delivery_status"] = dv["status"] if dv else None
        repeats = {}
        for acc, pid, price, upd in slc.repeat_keys(raw, d, ctx["policies"], ctx["rules"]):
            repeats[(acc, pid, price)] = int(conn.execute(
                text(SQL_REPEAT).bindparams(bindparam("pids", expanding=True)),
                {"a": acc, "pids": list(pk.policy_ids(pid)), "p": price, "upd": upd}).scalar() or 0)
    lines = slc.build_lines(raw, d, ctx["policies"], ctx["rules"], targets, repeats)
    for o in orders:   # [P7-2d] 주문 합계 보정 행 (주문 합계 = 실제 청구액)
        dv = dmap.get(str(o["delivery_id"])) if o.get("delivery_id") is not None else None
        o["delivery_meal"] = dv["meal_type"] if dv else None
        o["delivery_status"] = dv["status"] if dv else None
    lines += slc.order_adjust_lines(lines, orders, targets)
    return lines, slc.lines_total(lines) - order_total


# ---------------------------------------------------------------- [P7-0b] 환불 사유
def load_taxonomy() -> list[dict]:
    cats = dash_db.rows("SELECT id, major, name, sort, active FROM refund_categories")
    kws = dash_db.rows("SELECT category_id, keyword, kind FROM refund_keywords")
    return calc.build_taxonomy(cats, kws)


def load_overrides() -> tuple[dict[str, int], dict[int, int]]:
    memo = {r["memo_norm"]: int(r["category_id"])
            for r in dash_db.rows("SELECT memo_norm, category_id FROM refund_memo_overrides")}
    row = {int(r["detail_id"]): int(r["category_id"])
           for r in dash_db.rows("SELECT detail_id, category_id FROM refund_row_overrides")}
    return memo, row


# [P7-1c] delivery_id 추가 (환불 → 배송 건·매니저 연결)
SQL_FACT_REFUNDS = """
SELECT work_date, detail_id, order_id, account_id, address_id, delivery_id, product_id, qty, amount_vat, amount_ex, memo
FROM fact_refund WHERE work_date BETWEEN :a AND :b AND NOT is_internal
ORDER BY work_date, detail_id
"""


def refund_fact_rows(frm: date, to: date) -> list[dict]:
    """[P7-1a] 저장된 환불 행 (직원식 제외, 분류 전) — 분류·미리보기 공용."""
    return dash_db.rows(SQL_FACT_REFUNDS, {"a": frm, "b": to})


# [P7-1f] 환불 사유 화면은 최근 FRESH_DAYS일을 원본에서 바로 읽는다 — 오늘·어제(저장 안 함)와
#         오늘 이미 저장된 날짜에 뒤늦게 등록된 환불까지 바로 보이게. 환불 등록은 배송 후 최대 +8일 (2026-08~12 조회)
FRESH_DAYS = 10
SQL_REFUNDS_RANGE = (SQL_REFUNDS
                     .replace("SELECT od.id AS detail_id", "SELECT o.delivery_date AS work_date, od.id AS detail_id", 1)
                     .replace("WHERE o.delivery_date = :d", "WHERE o.delivery_date BETWEEN :a AND :b", 1))


def fresh_refund_rows(frm: date, to: date) -> list[dict]:
    """[P7-1f] 원본에서 바로 읽은 환불 행 — refund_fact_rows와 같은 모양, 직원식 제외. 운영 DB SELECT 1번."""
    with get_engine().connect() as conn:
        raw = [dict(r) for r in conn.execute(
            text(SQL_REFUNDS_RANGE).bindparams(bindparam("lineups", expanding=True)),
            {"a": frm, "b": to, "lineups": list(QUERY_IDS)}).mappings()]
    out = []
    for src, row in zip(raw, calc.refund_rows(raw, day_aggregate.internal_targets())):
        if row["is_internal"]:
            continue
        d = src["work_date"]
        out.append({**row, "work_date": d.date() if isinstance(d, datetime) else d})
    return sorted(out, key=lambda r: (r["work_date"], r["detail_id"]))


def recent_refund_rows(frm: date, to: date, now: datetime | None = None) -> tuple[list[dict], list[str]]:
    """[P7-1f] 저장분 + 최근 FRESH_DAYS일은 원본. 반환 = (행, 원본에서 읽은 날짜)."""
    today = (now or datetime.now(KST)).date()
    a, b = max(frm, today - timedelta(days=FRESH_DAYS - 1)), min(to, today)
    if a > b:
        return refund_fact_rows(frm, to), []
    saved = [r for r in refund_fact_rows(frm, to) if not a <= r["work_date"] <= b]
    return saved + fresh_refund_rows(a, b), [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def classify_rows(rows: list[dict]) -> list[dict]:
    """[P7-1c] 환불 행 + 분류 결과. 분류는 저장하지 않고 매번 계산 → 키워드 수정이 지난 데이터에도 반영."""
    tax = load_taxonomy()
    memo_over, row_over = load_overrides()
    out = []
    for r in rows:
        res = calc.resolve(r["detail_id"], r["memo"], tax, memo_over, row_over)
        out.append({**r, "category": res["name"], "major": res["major"], "kind": res["kind"],
                    "category_id": res["category_id"], "candidates": res["candidates"],
                    "keywords": res["keywords"], "comp": calc.comp_tags(r["memo"]),
                    "incident": calc.incident_key(r["memo"])})
    return out


def classified_refunds(frm: date, to: date) -> list[dict]:
    """기간 환불 행 + 분류 결과 (직원식 제외)."""
    return classify_rows(refund_fact_rows(frm, to))


def refund_summary(frm: date, to: date) -> dict:
    return calc.summarize(classified_refunds(frm, to))


def refund_memo_groups(frm: date, to: date) -> list[dict]:
    return calc.memo_groups(classified_refunds(frm, to))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    a = date.fromisoformat(args[0])
    b = date.fromisoformat(args[1]) if len(args) > 1 else a
    res = ensure_range(a, b, force="--force" in sys.argv)
    bad = [s for s in res["saved"] if not calc.diff_ok(s["refund_diff"], s["refunds"])]
    print(f"저장 {len(res['saved'])}일 / 실패 {len(res['failed'])}일 / 실시간(저장 안 함) {len(res['live'])}일")
    print("실패:", res["failed"])
    print("상품 행 합계 ≠ 주문 합계인 날:", [(s["date"], s["lines_diff"]) for s in res["saved"] if s.get("lines_diff")])
    print("주문 합계 보정(부가세 포함):", [(s["date"], s["adjust"]) for s in res["saved"] if s.get("adjust")])   # [P7-2d]
    print("환불 합계 차이가 큰 날:", [(s["date"], s["refund_diff"], s["refunds"]) for s in bad])
    print("환불 분류 (카테고리별):")
    for name, v in sorted(refund_summary(a, b).items(), key=lambda kv: -kv[1]["amount_vat"]):
        print(f"  {v['major']} / {name}: {v['n']}건 {v['qty']}개 {v['amount_vat']:,}원(부가세 포함) · 직접 지정 {v['manual']}건")
    left = [g for g in refund_memo_groups(a, b) if g["kind"] in ("none", "multi")]
    print(f"미분류·복수사유 메모 묶음 {len(left)}개:")
    for g in left[:30]:
        print(f"  [{g['category']}] {g['examples']} {g['n']}건 후보={g['candidates']}")
