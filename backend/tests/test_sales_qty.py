from app.services import sales_calc as calc


def L(pid, qty, lu=None, refund=False, internal=False, cancelled=False, meal="lunch"):
    return {"product_id": pid, "product_name": f"p{pid}", "qty": qty, "lineup": lu, "is_refund": refund,
            "is_internal": internal, "cancelled": cancelled, "meal": meal, "work_date": "2025-01-02", "amount_ex": 0}


ROWS = [L(4, 10, "gajung"), L(4, 2, "gajung", refund=True), L(8, 5), L(4, 3, "gajung", internal=True),
        L(4, 7, "gajung", cancelled=True), L(0, 1), L(2, 4, "gajung", meal="dinner")]


def test_qty_totals_rules():
    assert calc.qty_totals(ROWS) == {"sold_qty": 20, "lineup_qty": 15, "other_qty": 5}
    assert calc.qty_totals(ROWS, "dinner") == {"sold_qty": 4, "lineup_qty": 4, "other_qty": 0}
    assert calc.qty_totals([]) == {"sold_qty": 0, "lineup_qty": 0, "other_qty": 0}


def test_qty_totals_matches_lineup_table():
    rows = calc.lineup_rows(ROWS)
    assert sum(r["qty"] for r in rows if r["key"] != "p0") == calc.qty_totals(ROWS)["sold_qty"]
