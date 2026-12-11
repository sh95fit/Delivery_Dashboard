from datetime import date as D

from app.services import sales_calc as calc

S = [
    dict(work_date="2026-12-01", address_id=1, account_id=10, meals=5, net_revenue=100),
    dict(work_date="2026-12-02", address_id=1, account_id=10, meals=5, net_revenue=100, cancelled=True),
    dict(work_date="2026-12-02", address_id=2, account_id=20, meals=3, internal_net=30, is_internal=True),
    dict(work_date="2026-12-02", address_id=3, account_id=30, net_revenue=7, unlinked=True),
]


def test_delivery_counts():
    t = calc.totals(S, D(2026, 12, 1), D(2026, 12, 2), lambda d: True)
    assert (t["stops"], t["addresses"], t["accounts"], t["cancel_stops"]) == (3, 2, 2, 1)
    assert (t["internal_stops"], t["internal_meals"], t["internal_net"]) == (1, 3, 30)
    assert (t["unlinked_stops"], t["unlinked_net"]) == (1, 7)
    assert t["net_revenue"] == 207


def test_weekday_keeps_unlinked_only_day():
    one = [dict(work_date="2026-12-06", address_id=3, account_id=30, net_revenue=7, unlinked=True)]
    rows = calc.by_weekday(one, D(2026, 12, 6), D(2026, 12, 6), lambda d: False)
    assert [(r["label"], r["net_revenue"], r["stops"], r["unlinked_stops"]) for r in rows] == [("일", 7, 0, 1)]
