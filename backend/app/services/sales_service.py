"""[P7-1c] 매출 관리 조회 (ANALYTICS.md 7장) — 권한: 매출 관리(sales) R.

- 원천 = 스냅샷(fact_stop_day · fact_day · fact_refund) + 오늘·어제는 실시간(rfs.live_day, 저장 때와 같은 행)
- 숫자는 새로 계산하지 않고 배송 건·환불 행을 기간·기준별로 더하기만 한다 (sales_calc)
- 저장 안 된 날은 한 번에 FILL_LIMIT일까지 채움(최근 날짜부터). 남은 날은 meta.pending → 다시 조회하면 이어서 채움
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

from sqlalchemy import bindparam, text

from app.database import get_engine
from app.services import calendar_service, dash_db
from app.services import revenue_facts_service as rfs
from app.services import sales_calc as calc
from app.services import day_aggregate, price_kind            # [P7-2b-3]
from app.services import sale_impact_calc as sic
from app.services import day_aggregate, price_kind            # [P7-2b-3]
from app.services import sale_impact_calc as sic
from app.services.day_aggregate import KST

logger = logging.getLogger("sales")

FILL_LIMIT = 40

SQL_STOPS = """
SELECT work_date, stop_key, meal, manager_id, manager_name, address_id, account_id, address_name, sido, gu,
       is_internal, cancelled, meals, lunch_meals, dinner_meals, gross_revenue, refund_amount, net_revenue,
       internal_net, cancel_loss, lineups
FROM fact_stop_day WHERE work_date BETWEEN :a AND :b
"""
SQL_DAYS = "SELECT work_date, mode, totals FROM fact_day WHERE work_date BETWEEN :a AND :b ORDER BY work_date"
SQL_ACC_NAMES = "SELECT id, name FROM accounts WHERE id IN :ids"


def _json(raw) -> dict:
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return {}
    return dict(raw or {})


def _clip(frm: date, to: date, now: datetime) -> tuple[date, date]:
    today = now.date()
    if frm > today:
        raise ValueError("오늘 이후 날짜는 조회할 수 없습니다")
    to = min(to, today)
    if to < frm:
        raise ValueError("조회 종료일이 시작일보다 빠릅니다")
    if (to - frm).days + 1 > rfs.MAX_DAYS:
        raise ValueError(f"조회 기간은 {rfs.MAX_DAYS}일 이내로 지정하세요")
    return frm, to


def load(frm: date, to: date, now: datetime | None = None, refunds: bool = False) -> dict:
    now = now or datetime.now(KST)
    frm, to = _clip(frm, to, now)
    live_from = now.date() - timedelta(days=rfs.LIVE_DAYS - 1)          # 어제부터 실시간
    live_days = [d for d in calc.days_of(frm, to) if d >= live_from]
    pending, failed = [], []
    try:
        fill = rfs.ensure_range(frm, to, now, limit=FILL_LIMIT)
        pending, failed = list(fill.get("pending") or []), list(fill.get("failed") or [])
    except Exception as exc:  # noqa: BLE001 - 채우기 실패해도 저장된 데이터로 보여줌
        logger.exception("매출 스냅샷 채우기 실패 %s~%s", frm, to)
        failed = [{"date": None, "error": str(exc)}]

    live_set = set(live_days)
    stops = [s for s in dash_db.rows(SQL_STOPS, {"a": frm, "b": to}) if s["work_date"] not in live_set]
    days = [r for r in dash_db.rows(SQL_DAYS, {"a": frm, "b": to}) if r["work_date"] not in live_set]
    refs = [r for r in rfs.refund_fact_rows(frm, to) if r["work_date"] not in live_set] if refunds else []
    for d in live_days:
        try:
            f = rfs.live_day(d, now)
        except Exception as exc:  # noqa: BLE001
            logger.exception("실시간 매출 집계 실패 %s", d)
            failed.append({"date": d.isoformat(), "error": str(exc)})
            continue
        stops += f["stops"]
        days.append({"work_date": d, "mode": f["mode"], "totals": f["totals"]})
        if refunds:
            refs += f["refunds"]
    for s in stops:
        s["lineups"] = _json(s.get("lineups"))
    return {"frm": frm, "to": to, "stops": stops, "days": days, "refunds": refs,
            "live": [d.isoformat() for d in live_days], "pending": pending, "failed": failed}


def _meta(cur: dict) -> dict:
    is_open = calendar_service.open_checker(cur["frm"], cur["to"])      # [P7-2a] 예상치 = 영업일만 (휴무일 제외)
    est = [calc.as_date(d["work_date"]) for d in cur["days"] if d.get("mode") != "delivery"]
    return {"from": cur["frm"].isoformat(), "to": cur["to"].isoformat(), "live": cur["live"],
            "pending": cur["pending"], "failed": cur["failed"],
            "estimated": [d.isoformat() for d in est if is_open(d)]}


def _account_names(ids) -> dict[int, str]:
    ids = sorted({int(i) for i in ids if i is not None})
    if not ids:
        return {}
    try:
        with get_engine().connect() as conn:
            rows = conn.execute(text(SQL_ACC_NAMES).bindparams(bindparam("ids", expanding=True)),
                                {"ids": ids}).mappings().all()
        return {int(r["id"]): r["name"] for r in rows}
    except Exception:  # noqa: BLE001 - 이름은 표시용
        logger.exception("고객사 이름 조회 실패")
        return {}


def overview(frm: date, to: date, gran: str = "day", meal: str = "all",
             cmp_from: date | None = None, cmp_to: date | None = None) -> dict:
    calc.check(gran=gran, meal=meal)
    now = datetime.now(KST)
    cur = load(frm, to, now)
    stops = calc.pick_meal(cur["stops"], meal)
    is_open = calendar_service.open_checker(cur["frm"], cur["to"])
    out = {"meta": _meta(cur), "gran": gran, "meal": meal,
           "totals": calc.totals(stops, cur["frm"], cur["to"], is_open),
           "series": calc.series(stops, cur["frm"], cur["to"], gran, is_open)}
    if cmp_from and cmp_to:
        prev = load(cmp_from, cmp_to, now)
        p_open = calendar_service.open_checker(prev["frm"], prev["to"])
        out["compare"] = {"from": prev["frm"].isoformat(), "to": prev["to"].isoformat(),
                          "totals": calc.totals(calc.pick_meal(prev["stops"], meal), prev["frm"], prev["to"], p_open),
                          "pending": prev["pending"], "failed": prev["failed"]}      # [P7-2a-1]
    return out


def _dim_rows(cur: dict, dim: str, meal: str) -> list[dict]:
    if dim == "lineup":
        return calc.with_share(calc.by_lineup(cur["stops"], meal), sort=False)
    stops = calc.pick_meal(cur["stops"], meal)
    if dim == "weekday":
        is_open = calendar_service.open_checker(cur["frm"], cur["to"])
        return calc.with_share(calc.by_weekday(stops, cur["frm"], cur["to"], is_open), sort=False)
    return calc.with_share(calc.by_key(stops, dim))


def breakdown(frm: date, to: date, dim: str, meal: str = "all",
              cmp_from: date | None = None, cmp_to: date | None = None) -> dict:
    calc.check(dim=dim, meal=meal)
    now = datetime.now(KST)
    cur = load(frm, to, now)
    rows = _dim_rows(cur, dim, meal)
    out = {"meta": _meta(cur), "dim": dim, "meal": meal}
    if cmp_from and cmp_to:
        prev = load(cmp_from, cmp_to, now)
        rows = calc.with_compare(rows, _dim_rows(prev, dim, meal))
        out["compare"] = {"from": prev["frm"].isoformat(), "to": prev["to"].isoformat(),
                          "pending": prev["pending"], "failed": prev["failed"]}      # [P7-2a-1]
    if dim == "account":
        names = _account_names(int(r["key"]) for r in rows if r["key"] != "none")
        for r in rows:
            if r["key"] != "none":
                r["label"] = names.get(int(r["key"])) or f"고객사 {r['key']}"
    out["rows"] = rows
    return out


def refunds(frm: date, to: date, gran: str = "week") -> dict:
    calc.check(gran=gran)
    cur = load(frm, to, refunds=True)
    rows = rfs.classify_rows(cur["refunds"])
    rep = calc.refund_report(rows, cur["stops"], cur["frm"], cur["to"], gran)
    names = _account_names(it["account_id"] for it in rep["items"] if it.get("account_id"))
    for it in rep["items"]:
        it["account_name"] = names.get(int(it["account_id"])) if it.get("account_id") else None
    base = calc.day_base([_json(d.get("totals")) for d in cur["days"]])
    # check ≈ 0: 환불 행 합(직원식 제외) = build_day 환불 + 배송 취소 건 환불 (행마다 반올림 ±1원)
    rep.update(meta=_meta(cur), gran=gran, base=base,
               check=rep["total"]["amount_ex"] - base["refund_amount"] - base["cancel_refund"])
    return rep


# ---------------------------------------------------------------- [P7-2b-3] 매출 영향 내역 · 상품별 매출 (전 상품)
SQL_LINE_AGG = """
SELECT product_id, MAX(product_name) AS product_name, lineup, meal, kind, is_refund, is_internal, cancelled, account_id,
       COUNT(*) AS n, SUM(qty) AS qty, SUM(amount_ex) AS amount_ex, SUM(impact_ex) AS impact_ex,
       SUM(amount_vat) AS amount_vat, SUM(impact_vat) AS impact_vat
FROM fact_sale_line WHERE work_date BETWEEN :a AND :b
GROUP BY product_id, lineup, meal, kind, is_refund, is_internal, cancelled, account_id
"""
SQL_KIND_DAY = """
SELECT work_date, meal, kind, SUM(impact_ex) AS impact_ex FROM fact_sale_line
WHERE work_date BETWEEN :a AND :b AND NOT is_refund AND NOT is_internal
GROUP BY work_date, meal, kind
"""
SQL_LINES_CHECK = """
SELECT COUNT(*) AS days, COUNT(*) FILTER (WHERE lines_diff <> 0) AS bad,
       COUNT(*) FILTER (WHERE lines_diff IS NULL) AS missing, COALESCE(SUM(ABS(lines_diff)), 0) AS diff
FROM fact_day WHERE work_date BETWEEN :a AND :b
"""
SQL_LINE_ROWS = """
SELECT work_date, detail_id, order_id, account_id, address_id, product_id, product_name, lineup, meal, kind,
       qty, price, base_price, amount_vat, impact_vat, impact_ex, COUNT(*) OVER () AS total
FROM fact_sale_line
WHERE work_date BETWEEN :a AND :b AND NOT is_refund AND NOT is_internal AND kind = :k
  AND (:meal = 'all' OR meal = :meal) AND (CAST(:acc AS INT) IS NULL OR account_id = :acc)
ORDER BY impact_ex, work_date DESC, detail_id
LIMIT :lim OFFSET :off
"""
SQL_ADDR_STREETS = "SELECT id, street_address FROM addresses WHERE id IN :ids"


def _live_lines(days: list[date]) -> tuple[list[dict], list[dict]]:
    """오늘·어제 = 저장 때와 같은 함수로 실시간 계산 (n=1)."""
    if not days:
        return [], []
    ctx, tg = rfs.price_ctx(log=False), day_aggregate.internal_targets()
    out, diffs = [], []
    for d in days:
        lines, diff = rfs.build_lines(d, ctx, tg)
        for ln in lines:
            ln.update(work_date=d, n=1)
        out += lines
        diffs.append({"date": d.isoformat(), "diff": diff})
    return out, diffs


def _load_lines(frm: date, to: date, now: datetime) -> dict:
    frm, to = _clip(frm, to, now)
    live_from = now.date() - timedelta(days=rfs.LIVE_DAYS - 1)
    pending, failed = [], []
    try:
        fill = rfs.ensure_range(frm, to, now, limit=FILL_LIMIT)
        pending, failed = list(fill.get("pending") or []), list(fill.get("failed") or [])
    except Exception as exc:  # noqa: BLE001
        logger.exception("매출 스냅샷 채우기 실패 %s~%s", frm, to)
        failed = [{"date": None, "error": str(exc)}]
    b = min(to, live_from - timedelta(days=1))           # 저장분은 그저께까지
    p = {"a": frm, "b": b}
    rows = dash_db.rows(SQL_LINE_AGG, p) if b >= frm else []
    kday = dash_db.rows(SQL_KIND_DAY, p) if b >= frm else []
    chk = dash_db.rows(SQL_LINES_CHECK, p)[0] if b >= frm else {"days": 0, "bad": 0, "missing": 0, "diff": 0}
    chk = {k: int(v or 0) for k, v in chk.items()}
    live_days = [d for d in calc.days_of(frm, to) if d >= live_from]
    try:
        live, diffs = _live_lines(live_days)
    except Exception as exc:  # noqa: BLE001
        logger.exception("실시간 상품 행 계산 실패")
        live, diffs = [], []
        failed.append({"date": None, "error": str(exc)})
    rows += live
    kday += [{"work_date": x["work_date"], "meal": x["meal"], "kind": x["kind"], "impact_ex": x["impact_ex"]}
             for x in live if not x["is_refund"] and not x["is_internal"]]
    chk["days"] += len(diffs)
    chk["bad"] += sum(1 for x in diffs if x["diff"])
    chk["diff"] += sum(abs(x["diff"]) for x in diffs)
    return {"frm": frm, "to": to, "rows": rows, "kday": kday, "check": chk, "pending": pending, "failed": failed,
            "live": [d.isoformat() for d in live_days]}


def impact(frm: date, to: date, meal: str = "all", gran: str = "month") -> dict:
    sic.check(meal, gran)
    cur = _load_lines(frm, to, datetime.now(KST))
    rows = sic.pick(cur["rows"], meal)
    accs = sic.accounts(rows)
    names = _account_names(a["account_id"] for a in accs["rows"] if a["account_id"] is not None)
    for a in accs["rows"]:
        a["account_name"] = names.get(int(a["account_id"])) if a["account_id"] is not None else None
    return {"meta": {"from": cur["frm"].isoformat(), "to": cur["to"].isoformat(), "live": cur["live"],
                     "pending": cur["pending"], "failed": cur["failed"]},
            "meal": meal, "gran": gran, "waterfall": sic.waterfall(rows), "kinds": sic.kinds(rows),
            "products": sic.products(rows), "accounts": accs,
            "series": sic.series(sic.pick(cur["kday"], meal), gran), "order_check": cur["check"]}


def impact_rows(frm: date, to: date, kind: str, meal: str = "all", account_id: int | None = None,
                offset: int = 0, limit: int = 50) -> dict:
    """유형별 행 목록 (영향 큰 순). 저장분만 — 오늘·어제 행은 저장 후(이틀 뒤) 표시."""
    sic.check(meal)
    if kind not in price_kind.LABELS:
        raise ValueError("가격 유형이 올바르지 않습니다")
    now = datetime.now(KST)
    frm, to = _clip(frm, to, now)
    b = min(to, now.date() - timedelta(days=rfs.LIVE_DAYS))
    limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
    rows = dash_db.rows(SQL_LINE_ROWS, {"a": frm, "b": b, "k": kind, "meal": meal, "acc": account_id,
                                        "lim": limit, "off": offset}) if b >= frm else []
    total = int(rows[0]["total"]) if rows else 0
    names = _account_names(r["account_id"] for r in rows)
    streets: dict[int, str] = {}
    ids = sorted({int(r["address_id"]) for r in rows if r.get("address_id") is not None})
    if ids:
        try:
            with get_engine().connect() as conn:
                streets = {int(x["id"]): x["street_address"] for x in conn.execute(
                    text(SQL_ADDR_STREETS).bindparams(bindparam("ids", expanding=True)), {"ids": ids}).mappings()}
        except Exception:  # noqa: BLE001 - 표시용
            logger.exception("배송지 주소 조회 실패")
    for r in rows:
        r.pop("total", None)
        r["account_name"] = names.get(int(r["account_id"])) if r.get("account_id") is not None else None
        r["street_address"] = streets.get(int(r["address_id"])) if r.get("address_id") is not None else None
    return {"kind": kind, "label": price_kind.LABELS[kind], "total": total, "offset": offset, "limit": limit,
            "saved_to": b.isoformat(), "rows": rows}


# ---------------------------------------------------------------- [P7-2b-3] 매출 영향 내역 · 상품별 매출 (전 상품)
SQL_LINE_AGG = """
SELECT product_id, MAX(product_name) AS product_name, lineup, meal, kind, is_refund, is_internal, cancelled, account_id,
       COUNT(*) AS n, SUM(qty) AS qty, SUM(amount_ex) AS amount_ex, SUM(impact_ex) AS impact_ex,
       SUM(amount_vat) AS amount_vat, SUM(impact_vat) AS impact_vat
FROM fact_sale_line WHERE work_date BETWEEN :a AND :b
GROUP BY product_id, lineup, meal, kind, is_refund, is_internal, cancelled, account_id
"""
SQL_KIND_DAY = """
SELECT work_date, meal, kind, SUM(impact_ex) AS impact_ex FROM fact_sale_line
WHERE work_date BETWEEN :a AND :b AND NOT is_refund AND NOT is_internal
GROUP BY work_date, meal, kind
"""
SQL_LINES_CHECK = """
SELECT COUNT(*) AS days, COUNT(*) FILTER (WHERE lines_diff <> 0) AS bad,
       COUNT(*) FILTER (WHERE lines_diff IS NULL) AS missing, COALESCE(SUM(ABS(lines_diff)), 0) AS diff
FROM fact_day WHERE work_date BETWEEN :a AND :b
"""
SQL_LINE_ROWS = """
SELECT work_date, detail_id, order_id, account_id, address_id, product_id, product_name, lineup, meal, kind,
       qty, price, base_price, amount_vat, impact_vat, impact_ex, COUNT(*) OVER () AS total
FROM fact_sale_line
WHERE work_date BETWEEN :a AND :b AND NOT is_refund AND NOT is_internal AND kind = :k
  AND (:meal = 'all' OR meal = :meal) AND (CAST(:acc AS INT) IS NULL OR account_id = :acc)
ORDER BY impact_ex, work_date DESC, detail_id
LIMIT :lim OFFSET :off
"""
SQL_ADDR_STREETS = "SELECT id, street_address FROM addresses WHERE id IN :ids"


def _live_lines(days: list[date]) -> tuple[list[dict], list[dict]]:
    """오늘·어제 = 저장 때와 같은 함수로 실시간 계산 (n=1)."""
    if not days:
        return [], []
    ctx, tg = rfs.price_ctx(log=False), day_aggregate.internal_targets()
    out, diffs = [], []
    for d in days:
        lines, diff = rfs.build_lines(d, ctx, tg)
        for ln in lines:
            ln.update(work_date=d, n=1)
        out += lines
        diffs.append({"date": d.isoformat(), "diff": diff})
    return out, diffs


def _load_lines(frm: date, to: date, now: datetime) -> dict:
    frm, to = _clip(frm, to, now)
    live_from = now.date() - timedelta(days=rfs.LIVE_DAYS - 1)
    pending, failed = [], []
    try:
        fill = rfs.ensure_range(frm, to, now, limit=FILL_LIMIT)
        pending, failed = list(fill.get("pending") or []), list(fill.get("failed") or [])
    except Exception as exc:  # noqa: BLE001
        logger.exception("매출 스냅샷 채우기 실패 %s~%s", frm, to)
        failed = [{"date": None, "error": str(exc)}]
    b = min(to, live_from - timedelta(days=1))           # 저장분은 그저께까지
    p = {"a": frm, "b": b}
    rows = dash_db.rows(SQL_LINE_AGG, p) if b >= frm else []
    kday = dash_db.rows(SQL_KIND_DAY, p) if b >= frm else []
    chk = dash_db.rows(SQL_LINES_CHECK, p)[0] if b >= frm else {"days": 0, "bad": 0, "missing": 0, "diff": 0}
    chk = {k: int(v or 0) for k, v in chk.items()}
    live_days = [d for d in calc.days_of(frm, to) if d >= live_from]
    try:
        live, diffs = _live_lines(live_days)
    except Exception as exc:  # noqa: BLE001
        logger.exception("실시간 상품 행 계산 실패")
        live, diffs = [], []
        failed.append({"date": None, "error": str(exc)})
    rows += live
    kday += [{"work_date": x["work_date"], "meal": x["meal"], "kind": x["kind"], "impact_ex": x["impact_ex"]}
             for x in live if not x["is_refund"] and not x["is_internal"]]
    chk["days"] += len(diffs)
    chk["bad"] += sum(1 for x in diffs if x["diff"])
    chk["diff"] += sum(abs(x["diff"]) for x in diffs)
    return {"frm": frm, "to": to, "rows": rows, "kday": kday, "check": chk, "pending": pending, "failed": failed,
            "live": [d.isoformat() for d in live_days]}


def impact(frm: date, to: date, meal: str = "all", gran: str = "month") -> dict:
    sic.check(meal, gran)
    cur = _load_lines(frm, to, datetime.now(KST))
    rows = sic.pick(cur["rows"], meal)
    accs = sic.accounts(rows)
    names = _account_names(a["account_id"] for a in accs["rows"] if a["account_id"] is not None)
    for a in accs["rows"]:
        a["account_name"] = names.get(int(a["account_id"])) if a["account_id"] is not None else None
    return {"meta": {"from": cur["frm"].isoformat(), "to": cur["to"].isoformat(), "live": cur["live"],
                     "pending": cur["pending"], "failed": cur["failed"]},
            "meal": meal, "gran": gran, "waterfall": sic.waterfall(rows), "kinds": sic.kinds(rows),
            "products": sic.products(rows), "accounts": accs,
            "series": sic.series(sic.pick(cur["kday"], meal), gran), "order_check": cur["check"]}


def impact_rows(frm: date, to: date, kind: str, meal: str = "all", account_id: int | None = None,
                offset: int = 0, limit: int = 50) -> dict:
    """유형별 행 목록 (영향 큰 순). 저장분만 — 오늘·어제 행은 저장 후(이틀 뒤) 표시."""
    sic.check(meal)
    if kind not in price_kind.LABELS:
        raise ValueError("가격 유형이 올바르지 않습니다")
    now = datetime.now(KST)
    frm, to = _clip(frm, to, now)
    b = min(to, now.date() - timedelta(days=rfs.LIVE_DAYS))
    limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
    rows = dash_db.rows(SQL_LINE_ROWS, {"a": frm, "b": b, "k": kind, "meal": meal, "acc": account_id,
                                        "lim": limit, "off": offset}) if b >= frm else []
    total = int(rows[0]["total"]) if rows else 0
    names = _account_names(r["account_id"] for r in rows)
    streets: dict[int, str] = {}
    ids = sorted({int(r["address_id"]) for r in rows if r.get("address_id") is not None})
    if ids:
        try:
            with get_engine().connect() as conn:
                streets = {int(x["id"]): x["street_address"] for x in conn.execute(
                    text(SQL_ADDR_STREETS).bindparams(bindparam("ids", expanding=True)), {"ids": ids}).mappings()}
        except Exception:  # noqa: BLE001 - 표시용
            logger.exception("배송지 주소 조회 실패")
    for r in rows:
        r.pop("total", None)
        r["account_name"] = names.get(int(r["account_id"])) if r.get("account_id") is not None else None
        r["street_address"] = streets.get(int(r["address_id"])) if r.get("address_id") is not None else None
    return {"kind": kind, "label": price_kind.LABELS[kind], "total": total, "offset": offset, "limit": limit,
            "saved_to": b.isoformat(), "rows": rows}
