from datetime import date

from app.services import analysis_calc as ac

D = date(2026, 11, 2)


def test_rank_meals_excludes_cancelled():
    stops = [{"work_date": D, "manager_id": 7, "account_id": 1, "net_revenue": 1000, "meals": 10,
              "is_internal": False, "cancelled": False},
             {"work_date": D, "manager_id": 7, "account_id": 1, "net_revenue": 0, "meals": 5,
              "is_internal": False, "cancelled": True}]
    alloc = [{"work_date": D, "manager_key": 7, "row_kind": "stop", "extra_kind": None, "account_id": 1,
              "meal": "lunch", "is_internal": False, "n": 1, "cost_total": 3000, "extra_ms": 0, "drive_ms": 0,
              "entry_ms": 0, "dist_m": 0, "entry_m": 0, "fuel": 0, "charge": 0}]
    a = ac.rank_accounts(stops, alloc, "all")
    m = ac.rank_managers(stops, alloc, "all", {7: "M"})
    assert a[0]["meals"] == 10 and m[0]["meals"] == 10
    assert a[0]["direct"] == 3000
