from datetime import date, datetime, timezone

from app.services import facts_schedule as fs

T = date(2026, 12, 14)


def test_prev_month_first():
    assert fs.prev_month_first(T) == date(2026, 11, 1)
    assert fs.prev_month_first(date(2026, 1, 5)) == date(2025, 12, 1)


def test_due():
    assert fs.due(2, 2, None, date(2026, 12, 13), T)
    assert not fs.due(1, 2, None, None, T)
    assert not fs.due(3, 2, T, None, T)
    assert not fs.due(3, 2, None, T, T)
    assert fs.due(3, 2, None, None, T)


def test_alloc_targets():
    a = datetime(2026, 12, 14, 1, tzinfo=timezone.utc)
    b = datetime(2026, 12, 14, 2, tzinfo=timezone.utc)
    rows = [
        {"month": date(2026, 8, 1), "saved_at": b, "alloc_version": None, "alloc_saved_at": None},
        {"month": date(2026, 9, 1), "saved_at": a, "alloc_version": "v", "alloc_saved_at": b},
        {"month": date(2026, 10, 1), "saved_at": b, "alloc_version": "v", "alloc_saved_at": a},
        {"month": date(2026, 11, 1), "saved_at": a, "alloc_version": "old", "alloc_saved_at": b},
        {"month": date(2026, 12, 1), "saved_at": a, "alloc_version": None, "alloc_saved_at": None},
    ]
    assert fs.alloc_targets(rows, "v", date(2026, 9, 1)) == [date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1)]
