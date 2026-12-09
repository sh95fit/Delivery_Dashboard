from datetime import date, datetime

from app.services import sale_line_calc as slc
from app.services.day_aggregate import ex_vat

RULES = [{"id": 1, "mode": "ratio", "value": "0.5", "product_ids": None, "active": True},
         {"id": 2, "mode": "amount", "value": "2200", "product_ids": None, "active": True}]
POLS = {(10, 4): {"price": 7000, "block": 0, "updated_at": datetime(2026, 2, 10, 17, 0)}}
D = date(2026, 1, 5)
T0 = {"address_ids": set(), "account_ids": set()}


def row(**kw):
    r = dict(detail_id=1, order_id=1, account_id=10, address_id=100, delivery_id="u1", source="web",
             order_meal=None, delivery_meal="lunch", delivery_status="complete", product_id=4,
             product_name="가정식", base_price=8800, is_refund=0, price=8800, qty=2, amount=17600)
    r.update(kw)
    return r


def test_meal_rules():
    assert slc.line_meal(row(product_id=35, delivery_meal="lunch")) == "dinner"   # 라인업 = 상품 식사
    assert slc.line_meal(row(product_id=5, delivery_meal="dinner")) == "dinner"   # 기타 = 배송 건 식사
    assert slc.line_meal(row(product_id=5, delivery_meal=None, order_meal="dinner")) == "dinner"
    assert slc.line_meal(row(product_id=5, delivery_meal=None)) == "lunch"
    assert slc.lineup_of(5) is None and slc.lineup_of(37) == "fresh"


def test_build_lines_kinds_and_total():
    raw = [row(), row(detail_id=2, price=7000, amount=14000),
           row(detail_id=3, is_refund=1, qty=1, amount=8800),
           row(detail_id=4, product_id=5, product_name="곱빼기", delivery_meal="dinner", price=4400, amount=8800),
           row(detail_id=5, address_id=999, delivery_status="cancel")]
    k = {l["detail_id"]: l for l in slc.build_lines(raw, D, POLS, RULES, {"address_ids": {999}, "account_ids": set()}, {})}
    assert k[1]["kind"] == "base" and k[1]["impact_vat"] == 0
    assert k[2]["kind"] == "contract_disc" and k[2]["impact_vat"] == -3600 and k[2]["impact_ex"] == ex_vat(-3600)
    assert k[3]["kind"] == "refund" and k[3]["is_refund"] and k[3]["impact_vat"] == 0
    assert k[4]["lineup"] is None and k[4]["meal"] == "dinner" and (k[4]["kind"], k[4]["rule_id"]) == ("rule", 1)
    assert k[5]["is_internal"] and k[5]["cancelled"]
    assert slc.lines_total(list(k.values())) == 17600 + 14000 - 8800 + 8800 + 17600


def test_prev_contract_uses_repeat_count():
    raw = [row(price=8000, amount=16000)]
    assert slc.repeat_keys(raw, D, POLS, RULES) == [(10, 4, 8000, date(2026, 2, 10))]
    assert slc.build_lines(raw, D, POLS, RULES, T0, {(10, 4, 8000): 3})[0]["kind"] == "prev_contract"
    assert slc.build_lines(raw, D, POLS, RULES, T0, {})[0]["kind"] == "adjust"
    assert slc.repeat_keys(raw, date(2026, 3, 1), POLS, RULES) == []          # 계약 수정 이후 판매


def test_policy_changes():
    cur = [{"id": 1, "account_id": 10, "product_id": 4, "price": 7000, "block": 0, "updated_at": None}]
    assert [c["change"] for c in slc.policy_changes(cur, {})] == ["seed"]
    last = {1: {"policy_id": 1, "account_id": 10, "product_id": 4, "price": 7000, "block": 0, "change": "seed"}}
    assert slc.policy_changes(cur, last) == []
    assert slc.policy_changes([{**cur[0], "price": 7500}], last)[0]["change"] == "price"
    assert slc.policy_changes([{**cur[0], "block": 1}], last)[0]["change"] == "block"
    assert [c["change"] for c in slc.policy_changes(cur + [{**cur[0], "id": 2, "product_id": 23}], last)] == ["new"]
    assert slc.policy_changes([], last)[0]["change"] == "deleted"
    gone = {1: {**last[1], "change": "deleted"}}
    assert slc.policy_changes(cur, gone)[0]["change"] == "new"
