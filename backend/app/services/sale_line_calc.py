"""[P7-2b-2] 판매된 모든 상품 행(라인업 + 기타) → 스냅샷 행 (순수 함수, DB 없음 → 단위 테스트 대상).

- 원천 = 운영 DB orders + order-details (삭제 제외) 전 상품. 판매 − 환불 합계 = orders.total_amount
- lineup = meal_rules.PRODUCTS 라인업 키 (gajung/fresh/light/pilot), 그 외 None = 기타 상품 (product_id별)
- meal = 라인업은 상품 식사(meal_rules), 기타는 배송 건 식사 → 주문 식사 → 중식
- route_meal = 배송 건 식사 → 주문 식사 → 중식 (매니저·노선 집계용)
- 가격 유형 = price_kind.classify (판매 행만). 환불 행은 kind='refund', 영향 0
"""
from __future__ import annotations

from datetime import date, datetime

from app.services import meal_rules
from app.services import price_kind as pk
from app.services.day_aggregate import ex_vat

MEALS = ("lunch", "dinner")


def _meal(v) -> str | None:
    return v if v in MEALS else None


def route_meal(r: dict) -> str:
    return _meal(r.get("delivery_meal")) or _meal(r.get("order_meal")) or "lunch"


def line_meal(r: dict) -> str:
    p = meal_rules.PRODUCTS.get(int(r["product_id"]))
    return p[1] if p else route_meal(r)


def lineup_of(product_id) -> str | None:
    p = meal_rules.PRODUCTS.get(int(product_id))
    return p[0] if p else None


def to_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def policy_map(rows) -> dict[tuple[int, int], dict]:
    """account_product_policy 행 → {(account_id, product_id): {price, block, updated_at}} (중복 0 확인됨)."""
    out = {}
    for r in rows:
        if r.get("account_id") is None or r.get("product_id") is None:
            continue
        out[(int(r["account_id"]), int(r["product_id"]))] = {
            "price": r.get("price"), "block": int(r.get("block") or 0), "updated_at": r.get("updated_at")}
    return out


def repeat_keys(raw, d: date, policies: dict, rules) -> list[tuple[int, int, int, date]]:
    """'이전 계약 단가' 후보 행만 → (고객사, 상품, 단가, 계약 수정일). 판매 횟수는 호출 쪽이 DB에서 센다."""
    keys = set()
    for r in raw:
        if int(r.get("is_refund") or 0) or r.get("account_id") is None:
            continue
        pid = int(r["product_id"])
        pol = pk.pick_policy(policies, r["account_id"], pid)
        if not pol or pol.get("updated_at") is None:
            continue
        kind, _ = pk.classify(price=r.get("price"), base=r.get("base_price"), product_id=pid,
                              policy=pol, d=d, repeat=pk.REPEAT_MIN, rules=rules)
        if kind == "prev_contract":
            keys.add((int(r["account_id"]), pid, int(r.get("price") or 0), to_date(pol["updated_at"])))
    return sorted(keys)


def build_lines(raw, d: date, policies: dict, rules, targets: dict, repeats: dict) -> list[dict]:
    addr = set(targets.get("address_ids") or ())
    acc = set(targets.get("account_ids") or ())
    out = []
    for r in raw:
        pid = int(r["product_id"])
        qty, price = int(r.get("qty") or 0), int(r.get("price") or 0)
        base = None if r.get("base_price") is None else int(r["base_price"])
        refund = bool(int(r.get("is_refund") or 0))
        amount = int(r.get("amount") or 0)
        if not refund and amount < 0:          # [P7-2d] 2023년 음수 판매 행(차감) = 환불
            refund, amount, price, qty = True, -amount, abs(price), abs(qty)
        aid = r.get("account_id")
        if refund:
            kind, rule_id, imp = "refund", None, 0
        else:
            pol = pk.pick_policy(policies, aid, pid)
            rep = repeats.get((int(aid), pid, price), 0) if aid is not None else 0
            kind, rule_id = pk.classify(price=price, base=base, product_id=pid, policy=pol,
                                        d=d, repeat=rep, rules=rules)
            imp = pk.impact(price, base, qty)
        out.append({
            "detail_id": int(r["detail_id"]), "order_id": int(r["order_id"]),
            "account_id": aid, "address_id": r.get("address_id"),
            "delivery_id": None if r.get("delivery_id") is None else str(r["delivery_id"]),
            "source": r.get("source"), "product_id": pid, "product_name": r.get("product_name"),
            "lineup": lineup_of(pid), "meal": line_meal(r), "route_meal": route_meal(r),
            "is_refund": refund,
            "is_internal": r.get("address_id") in addr or aid in acc,
            "cancelled": r.get("delivery_status") == "cancel",
            "qty": qty, "price": price, "base_price": base, "kind": kind, "rule_id": rule_id,
            "amount_vat": amount, "amount_ex": ex_vat(amount),
            "impact_vat": imp, "impact_ex": ex_vat(imp),
        })
    return out


def lines_total(lines) -> int:
    """판매 − 환불 (VAT 포함) — orders.total_amount 합계와 같아야 한다."""
    return sum(-l["amount_vat"] if l["is_refund"] else l["amount_vat"] for l in lines)


def policy_changes(cur_rows, last: dict) -> list[dict]:
    """현재 계약 단가 vs 마지막 기록 → 남길 변경 행. last = {policy_id: 마지막 기록}. 비어 있으면 전부 seed."""
    first = not last
    out, seen = [], set()
    for r in cur_rows:
        if r.get("account_id") is None or r.get("product_id") is None:
            continue
        pid_ = int(r["id"])
        seen.add(pid_)
        price = None if r.get("price") is None else int(r["price"])
        block = int(r.get("block") or 0)
        prev = last.get(pid_)
        if prev is None or prev.get("change") == "deleted":
            ch = "seed" if first else "new"
        elif (None if prev.get("price") is None else int(prev["price"])) != price:
            ch = "price"
        elif int(prev.get("block") or 0) != block:
            ch = "block"
        else:
            continue
        out.append({"policy_id": pid_, "account_id": int(r["account_id"]), "product_id": int(r["product_id"]),
                    "price": price, "block": block, "change": ch, "src_updated_at": r.get("updated_at")})
    for k, prev in last.items():
        if k not in seen and prev.get("change") != "deleted":
            out.append({"policy_id": int(k), "account_id": int(prev["account_id"]), "product_id": int(prev["product_id"]),
                        "price": prev.get("price"), "block": prev.get("block"), "change": "deleted",
                        "src_updated_at": None})
    return out


# ---------------------------------------------------------------- [P7-2d] 주문 합계 보정
ADJUST_PID = 0
ADJUST_KIND = "order_adjust"


def order_adjust_lines(lines, orders, targets: dict) -> list[dict]:
    """주문별 상품 행 합(판매 − 환불) ≠ orders.total_amount → 차이만큼 보정 행 1개.
    주문 합계 = 실제 청구액 (2023-03-20·2024-01-02·2025-11-12 원본 확인). detail_id = −order_id (상세 id와 안 겹침).
    영향 = 차이 → 워터폴 '기준가 매출 + 영향 = 판매 총매출' 유지."""
    addr = set(targets.get("address_ids") or ())
    acc = set(targets.get("account_ids") or ())
    by: dict[int, int] = {}
    for ln in lines:
        by[int(ln["order_id"])] = by.get(int(ln["order_id"]), 0) + (-ln["amount_vat"] if ln["is_refund"] else ln["amount_vat"])
    out = []
    for o in orders:
        oid = int(o["id"])
        diff = int(o.get("total_amount") or 0) - by.get(oid, 0)
        if not diff:
            continue
        aid, rm = o.get("account_id"), route_meal(o)
        out.append({
            "detail_id": -oid, "order_id": oid, "account_id": aid, "address_id": o.get("address_id"),
            "delivery_id": None if o.get("delivery_id") is None else str(o["delivery_id"]),
            "source": o.get("source"), "product_id": ADJUST_PID, "product_name": "주문 합계 보정",
            "lineup": None, "meal": rm, "route_meal": rm, "is_refund": False,
            "is_internal": o.get("address_id") in addr or aid in acc,
            "cancelled": o.get("delivery_status") == "cancel",
            "qty": 0, "price": 0, "base_price": None, "kind": ADJUST_KIND, "rule_id": None,
            "amount_vat": diff, "amount_ex": ex_vat(diff), "impact_vat": diff, "impact_ex": ex_vat(diff),
        })
    return out
