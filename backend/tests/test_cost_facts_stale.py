from datetime import date

from app.services import cost_facts_calc as cc

D = date(2026, 10, 5)


def _row(mk, **kw):
    r = {"work_date": D, "manager_key": mk, **{k: 0 for k in cc.COST_KEYS + cc.REF_KEYS}, "cost_total": 0}
    r.update(kw)
    return r


def test_same():
    assert cc.diff_rows([_row(1, labor=100, cost_total=100)], [_row(1, labor=100, cost_total=100)]) == 0


def test_late_input():
    assert cc.diff_rows([_row(1)], [_row(1, vehicle=500, cost_total=500)]) == 2


def test_moved_account():
    assert cc.diff_rows([_row(1, labor=100, cost_total=100)], [_row(2, labor=100, cost_total=100)]) == 4
