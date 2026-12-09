from datetime import date, datetime

from app.services import price_kind as pk

RULES = [{"id": 1, "name": "50% 할인", "mode": "ratio", "value": "0.5", "product_ids": None, "active": True},
         {"id": 2, "name": "프로모션가", "mode": "amount", "value": "2200", "product_ids": None, "active": True}]
POL = {"price": 7000, "block": 0, "updated_at": datetime(2026, 2, 10, 17, 14)}


def c(**kw):
    kw.setdefault("product_id", 4)
    kw.setdefault("rules", RULES)
    return pk.classify(**kw)


def test_order_basic():
    assert c(price=100, base=0) == ("no_base", None)
    assert c(price=8800, base=8800) == ("base", None)
    assert c(price=7000, base=8800, policy=POL) == ("contract_disc", None)
    assert c(price=0, base=8800, policy={**POL, "price": 0}) == ("contract_free", None)
    assert c(price=9000, base=8800, policy={**POL, "price": 9000}) == ("contract_up", None)
    assert c(price=0, base=8800, policy=POL) == ("free", None)          # 0원인데 계약은 7,000원
    assert c(price=0, base=8800) == ("free", None)


def test_rules_and_special():
    assert c(price=4400, base=8800) == ("rule", 1)
    assert c(price=2200, base=8800) == ("rule", 2)
    assert c(price=9500, base=8800) == ("special", None)                 # 기준가 초과 = 특별 단가
    assert c(price=8000, base=8800) == ("adjust", None)
    off = [{**RULES[0], "active": False}]
    assert c(price=4400, base=8800, rules=off) == ("adjust", None)
    only5 = [{**RULES[0], "product_ids": [5]}]
    assert c(price=4400, base=8800, rules=only5) == ("adjust", None)


def test_prev_contract_needs_date_and_repeat():
    early = date(2026, 2, 3)
    assert c(price=8000, base=8800, policy=POL, d=early, repeat=3) == ("prev_contract", None)
    assert c(price=8000, base=8800, policy=POL, d=early, repeat=2) == ("adjust", None)
    assert c(price=8000, base=8800, policy=POL, d=date(2026, 3, 1), repeat=9) == ("adjust", None)


def test_pick_policy_equiv_and_block():
    pols = {(10, 35): {"price": 7000, "block": 0}, (10, 4): {"price": 8000, "block": 1}}
    assert pk.pick_policy(pols, 10, 2)["price"] == 7000      # 구 석식 2 → 신 35 계약
    assert pk.pick_policy(pols, 10, 4) is None               # block=1 제외
    assert pk.pick_policy(pols, None, 4) is None


def test_impact():
    assert pk.impact(7000, 8800, 3) == -5400
    assert pk.impact(9500, 8800, 2) == 1400
    assert pk.impact(100, 0, 5) == 0
    assert set(pk.ORDER) == set(pk.LABELS)
