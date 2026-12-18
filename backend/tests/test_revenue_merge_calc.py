from datetime import date

from app.services import revenue_merge_calc as rm

D1, D2 = date(2026, 11, 2), date(2026, 11, 3)


def test_group_and_unlinked():
    stops = [
        {"work_date": D1, "manager_id": 12, "net_revenue": 100, "cancel_loss": 5},
        {"work_date": D1, "manager_id": 12, "net_revenue": 50, "cancel_loss": 0},
        {"work_date": "2026-11-02", "unlinked": True, "manager_id": None, "net_revenue": 24000},
        {"work_date": D2, "manager_id": 8, "net_revenue": 70},
    ]
    out = rm.by_day_manager(stops, skip_days=["2026-11-03"])
    assert out[D1][12] == {"net_revenue": 150, "cancel_loss": 5, "unlinked": 0}
    assert out[D1][None]["net_revenue"] == 24000 and out[D1][None]["unlinked"] == 24000
    assert D2 not in out


def test_usable():
    assert rm.usable([{"date": "2026-11-02", "error": "x"}])
    assert not rm.usable([{"date": None, "error": "x"}])
    assert rm.usable([]) and rm.usable(None)
