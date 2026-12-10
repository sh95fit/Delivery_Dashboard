"""[P7-2c-0] 상품 행 없이 저장된 날은 다시 저장."""
from datetime import date, datetime, timezone

from app.services.revenue_facts_calc import needs_save

TODAY = date(2026, 12, 10)
OLD = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_lines_missing_resaves():
    assert needs_save(date(2025, 3, 1), {"cache_version": "v", "saved_at": OLD, "lines_diff": None}, TODAY, "v", 35)


def test_lines_saved_keeps():
    assert not needs_save(date(2025, 3, 1), {"cache_version": "v", "saved_at": OLD, "lines_diff": 0}, TODAY, "v", 35)


def test_row_without_column_keeps_old_rule():
    assert not needs_save(date(2025, 3, 1), {"cache_version": "v", "saved_at": OLD}, TODAY, "v", 35)
