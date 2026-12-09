from datetime import date

import pytest

from app.services import sale_impact_calc as sic


def r(**kw):
    x = dict(product_id=4, product_name="가정식", lineup="gajung", meal="lunch", kind="base",
             is_refund=False, is_internal=False, cancelled=False, account_id=10,
             n=1, qty=1, amount_ex=8000, impact_ex=0, impact_vat=0)
    x.update(kw)
    return x


ROWS = [r(qty=10, amount_ex=80000),
        r(kind="contract_disc", qty=5, amount_ex=31818, impact_ex=-8182, impact_vat=-9000),
        r(kind="free", qty=2, amount_ex=0, impact_ex=-16000, impact_vat=-17600, account_id=20),
        r(is_refund=True, kind="refund", qty=1, amount_ex=8000),
        r(cancelled=True, qty=1, amount_ex=8000),
        r(is_internal=True, qty=3, amount_ex=24000),
        r(product_id=5, product_name="곱빼기", lineup=None, meal="dinner", qty=2, amount_ex=16000)]


def test_waterfall_balances():
    w = sic.waterfall(ROWS)
    assert w["gross"] == 80000 + 31818 + 0 + 8000 + 16000
    assert w["base_sales"] + w["impact"] == w["gross"]
    assert w["refund"] == 8000 and w["cancel"] == 8000
    assert w["net"] == w["gross"] - 8000 - 8000
    assert w["internal_net"] == 24000
    assert [s["key"] for s in w["steps"]] == ["base_sales", "contract_disc", "free", "gross", "refund", "cancel", "net"]
    assert w["steps"][-1]["value"] == w["net"]


def test_products_lineup_first_and_other_per_id():
    p = sic.products(ROWS)
    assert [o["key"] for o in p] == ["gajung", "p5"]
    assert p[0]["label"] == "가정식 도시락" and p[1]["label"] == "곱빼기" and p[1]["group"] == "other"
    assert p[0]["qty"] == 10 + 5 + 2 - 1 + 1
    assert sum(o["net_ex"] for o in p) == sic.waterfall(ROWS)["net"]


def test_kinds_accounts_meal():
    k = {o["key"]: o for o in sic.kinds(ROWS)}
    assert k["free"]["impact_vat"] == -17600 and "refund" not in k
    a = sic.accounts(ROWS)
    assert a["count"] == 2 and a["rows"][0]["account_id"] == 20
    assert a["rows"][0]["base_ex"] == 16000
    assert [o["key"] for o in sic.products(sic.pick(ROWS, "dinner"))] == ["p5"]


def test_series_and_check():
    s = sic.series([{"work_date": date(2026, 1, 5), "kind": "free", "impact_ex": -10},
                    {"work_date": date(2026, 1, 20), "kind": "free", "impact_ex": -5},
                    {"work_date": date(2026, 2, 1), "kind": "base", "impact_ex": 0}], "month")
    assert s == [{"key": "2026-01-01", "kinds": {"free": -15}, "total": -15},
                 {"key": "2026-02-01", "kinds": {}, "total": 0}]
    assert sic.bucket(date(2026, 12, 9), "week") == date(2026, 12, 7)
    with pytest.raises(ValueError):
        sic.check(meal="x")
