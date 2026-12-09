"""[P7-2b-3] 매출 영향 내역 · 상품별 매출 (순수 함수, DB 없음 → 단위 테스트 대상).

입력 행 = fact_sale_line 묶음(n·qty·amount·impact 합) 또는 실시간 행(n=1). 금액은 VAT 제외(_ex) 기준.
- 직원식(is_internal)은 매출이 아니므로 워터폴·표에서 빼고 internal_net으로 따로 보여준다
- 순매출 = 판매 총매출 − 환불 − 배송 취소 손실(취소 건의 판매 − 환불)
- 기준가 매출 = 판매 총매출 − 가격 유형 영향 합 → 기준가 매출 + Σ영향 = 판매 총매출 (항상 성립)
"""
from __future__ import annotations

from datetime import date, timedelta

from app.services import meal_rules
from app.services import price_kind as pk

MEALS = ("all", "lunch", "dinner")
GRANS = ("day", "week", "month", "year")
LINEUP_ORDER = list(meal_rules.LINEUP_LABELS)


def check(meal: str = "all", gran: str = "month") -> None:
    if meal not in MEALS:
        raise ValueError("식사 구분이 올바르지 않습니다")
    if gran not in GRANS:
        raise ValueError("집계 단위가 올바르지 않습니다")


def _i(v) -> int:
    return int(v or 0)


def pick(rows, meal: str):
    return list(rows) if meal == "all" else [r for r in rows if r.get("meal") == meal]


def _sgn(r) -> int:
    return -1 if r["is_refund"] else 1


def waterfall(rows) -> dict:
    biz = [r for r in rows if not r["is_internal"]]
    sales = [r for r in biz if not r["is_refund"]]
    gross = sum(_i(r["amount_ex"]) for r in sales)
    imp: dict[str, int] = {}
    for r in sales:
        imp[r["kind"]] = imp.get(r["kind"], 0) + _i(r["impact_ex"])
    base = gross - sum(imp.values())
    refund = sum(_i(r["amount_ex"]) for r in biz if r["is_refund"])
    cancel = sum(_sgn(r) * _i(r["amount_ex"]) for r in biz if r["cancelled"])
    net = gross - refund - cancel
    steps = [{"key": "base_sales", "label": "기준가 매출", "value": base, "total": True}]
    steps += [{"key": k, "label": pk.LABELS[k], "value": imp[k], "total": False}
              for k in pk.ORDER if imp.get(k)]
    steps += [{"key": "gross", "label": "판매 총매출", "value": gross, "total": True},
              {"key": "refund", "label": "환불", "value": -refund, "total": False},
              {"key": "cancel", "label": "배송 취소 손실", "value": -cancel, "total": False},
              {"key": "net", "label": "순매출", "value": net, "total": True}]
    return {"steps": steps, "base_sales": base, "impact": sum(imp.values()), "gross": gross,
            "refund": refund, "cancel": cancel, "net": net,
            "internal_net": sum(_sgn(r) * _i(r["amount_ex"]) for r in rows if r["is_internal"])}


def kinds(rows) -> list[dict]:
    sales = [r for r in rows if not r["is_internal"] and not r["is_refund"]]
    tot = sum(_i(r["qty"]) for r in sales) or 1
    acc: dict[str, dict] = {}
    for r in sales:
        o = acc.setdefault(r["kind"], {"key": r["kind"], "label": pk.LABELS.get(r["kind"], r["kind"]),
                                       "n": 0, "qty": 0, "amount_ex": 0, "impact_ex": 0, "impact_vat": 0})
        o["n"] += _i(r.get("n", 1)); o["qty"] += _i(r["qty"])
        o["amount_ex"] += _i(r["amount_ex"]); o["impact_ex"] += _i(r["impact_ex"]); o["impact_vat"] += _i(r["impact_vat"])
    out = sorted(acc.values(), key=lambda o: pk.ORDER.index(o["key"]) if o["key"] in pk.ORDER else 99)
    for o in out:
        o["qty_share"] = round(o["qty"] / tot, 4)
    return out


def product_key(r) -> str:
    return r["lineup"] or f"p{r['product_id']}"


def products(rows) -> list[dict]:
    biz = [r for r in rows if not r["is_internal"]]
    acc: dict[str, dict] = {}
    for r in biz:
        k = product_key(r)
        o = acc.setdefault(k, {
            "key": k, "group": "lineup" if r["lineup"] else "other",
            "label": meal_rules.LINEUP_LABELS.get(r["lineup"]) if r["lineup"] else (r.get("product_name") or f"상품 {r['product_id']}"),
            "product_ids": set(), "meals": set(), "qty": 0, "sales_ex": 0, "refund_ex": 0, "cancel_ex": 0, "impact_ex": 0})
        o["product_ids"].add(int(r["product_id"])); o["meals"].add(r["meal"])
        amt = _i(r["amount_ex"])
        if r["is_refund"]:
            o["refund_ex"] += amt; o["qty"] -= _i(r["qty"])
        else:
            o["sales_ex"] += amt; o["qty"] += _i(r["qty"]); o["impact_ex"] += _i(r["impact_ex"])
        if r["cancelled"]:
            o["cancel_ex"] += _sgn(r) * amt
    out = list(acc.values())
    for o in out:
        o["net_ex"] = o["sales_ex"] - o["refund_ex"] - o["cancel_ex"]
        o["product_ids"] = sorted(o["product_ids"])
        o["meal"] = "mix" if len(o["meals"]) > 1 else next(iter(o["meals"]))
        del o["meals"]
    total = sum(o["net_ex"] for o in out) or 1
    for o in out:
        o["share"] = round(o["net_ex"] / total, 4)
    lu = sorted((o for o in out if o["group"] == "lineup"),
                key=lambda o: LINEUP_ORDER.index(o["key"]) if o["key"] in LINEUP_ORDER else 99)
    ot = sorted((o for o in out if o["group"] == "other"), key=lambda o: -o["net_ex"])
    return lu + ot


def accounts(rows, limit: int = 20) -> dict:
    acc: dict = {}
    for r in rows:
        if r["is_internal"] or r["is_refund"] or not _i(r["impact_ex"]):
            continue
        o = acc.setdefault(r["account_id"], {"account_id": r["account_id"], "qty": 0, "amount_ex": 0,
                                             "impact_ex": 0, "kinds": {}})
        o["qty"] += _i(r["qty"]); o["amount_ex"] += _i(r["amount_ex"]); o["impact_ex"] += _i(r["impact_ex"])
        o["kinds"][r["kind"]] = o["kinds"].get(r["kind"], 0) + _i(r["impact_ex"])
    out = sorted(acc.values(), key=lambda o: (o["impact_ex"], str(o["account_id"])))
    for o in out:
        o["base_ex"] = o["amount_ex"] - o["impact_ex"]
    return {"count": len(out), "rows": out[:limit]}


def bucket(d: date, gran: str) -> date:
    if gran == "week":
        return d - timedelta(days=d.weekday())
    if gran == "month":
        return d.replace(day=1)
    if gran == "year":
        return d.replace(month=1, day=1)
    return d


def series(day_rows, gran: str) -> list[dict]:
    """day_rows = (work_date, kind, impact_ex) — 직원식·환불 제외된 판매 행 묶음."""
    acc: dict[date, dict] = {}
    for r in day_rows:
        d = r["work_date"] if isinstance(r["work_date"], date) else date.fromisoformat(str(r["work_date"])[:10])
        o = acc.setdefault(bucket(d, gran), {"kinds": {}, "total": 0})
        v = _i(r["impact_ex"])
        if v:
            o["kinds"][r["kind"]] = o["kinds"].get(r["kind"], 0) + v
            o["total"] += v
    return [{"key": k.isoformat(), **acc[k]} for k in sorted(acc)]
