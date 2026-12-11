from datetime import date as D

from app.services import sales_calc as calc


def test_addresses_distinct_stops_sum():
    S = [dict(work_date="2026-12-01", address_id=1, account_id=10),
         dict(work_date="2026-12-02", address_id=1, account_id=10),
         dict(work_date="2026-12-02", address_id=2, account_id=10),
         dict(work_date="2026-12-02", address_id=3, account_id=None, unlinked=True)]
    t = calc.totals(S, D(2026, 12, 1), D(2026, 12, 2), lambda d: True)
    assert (t["stops"], t["addresses"], t["accounts"]) == (3, 2, 1)


def test_series_addresses_per_bucket():
    S = [dict(work_date="2026-12-01", address_id=1, account_id=10),
         dict(work_date="2026-12-02", address_id=1, account_id=10)]
    rows = calc.series(S, D(2026, 12, 1), D(2026, 12, 2), "day", lambda d: True)
    assert [r["addresses"] for r in rows] == [1, 1]
    assert calc.series(S, D(2026, 12, 1), D(2026, 12, 2), "month", lambda d: True)[0]["addresses"] == 1
