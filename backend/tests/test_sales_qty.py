from app.services import sales_calc as calc


def L(pid, qty, lu=None, refund=False, internal=False, cancelled=False, meal="lunch"):
    return {"product_id": pid, "product_name": f"p{pid}", "qty": qty, "lineup": lu, "is_refund": refund,
            "is_internal": internal, "cancelled": cancelled, "meal": meal, "work_date": "2025-01-02", "amount_ex": 0}


ROWS = [L(4, 10, "gajung"), L(4, 2, "gajung", refund=True), L(8, 5), L(8, 1, refund=True),
        L(9, 2, internal=True), L(0, 1), L(8, 3, meal="dinner")]


def test_other_totals_same_rule_as_meals():
    assert calc.other_totals(ROWS) == {"other_qty": 10}          # 5 + 2 + 3 (환불·보정·라인업 제외)
    assert calc.other_totals(ROWS, "lunch") == {"other_qty": 7}
    assert calc.other_totals(ROWS, "dinner") == {"other_qty": 3}
    assert calc.other_totals([]) == {"other_qty": 0}


def test_add_total_meals():
    t = calc.add_total_meals({"meals": 100}, ROWS)
    assert (t["other_qty"], t["total_meals"]) == (10, 110)
    assert calc.add_total_meals({"meals": 7}, None)["total_meals"] == 7
