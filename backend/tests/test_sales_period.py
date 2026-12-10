from datetime import date as D

import pytest

from app.services import sales_period as sp


def r(unit, cmp, a, b, cl=None):
    x = sp.compare_range(unit, cmp, a, b, cl)
    return x["from"], x["to"]


def test_day_prev_same_weekday():
    assert r("day", "prev", D(2026, 12, 7), D(2026, 12, 7)) == (D(2026, 11, 30), D(2026, 11, 30))


def test_day_prev_skips_closed_and_zero_sales():
    off = {D(2026, 11, 30): "판매 0원", D(2026, 11, 23): "임시 휴무"}
    x = sp.compare_range("day", "prev", D(2026, 12, 7), D(2026, 12, 7), off.get)
    assert x["found"] and x["from"] == D(2026, 11, 16)
    assert [s["date"] for s in x["skipped"]] == [D(2026, 11, 30), D(2026, 11, 23)]


def test_day_prev_max_4_weeks():
    x = sp.compare_range("day", "prev", D(2026, 12, 7), D(2026, 12, 7), lambda d: "휴무")
    assert x["found"] is False and x["from"] is None and len(x["skipped"]) == 4


def test_day_yoy_364_marks_closed():
    x = sp.compare_range("day", "yoy", D(2026, 12, 7), D(2026, 12, 7),
                         lambda d: "임시 휴무" if d == D(2025, 12, 8) else None)
    assert (x["from"], x["closed"], x["found"]) == (D(2025, 12, 8), "임시 휴무", True)
    assert x["from"].weekday() == D(2026, 12, 7).weekday()


def test_week():
    assert r("week", "prev", D(2026, 11, 30), D(2026, 12, 3)) == (D(2026, 11, 23), D(2026, 11, 26))
    assert r("week", "yoy", D(2026, 11, 30), D(2026, 12, 3)) == (D(2025, 12, 1), D(2025, 12, 4))


def test_month():
    assert r("month", "prev", D(2026, 12, 1), D(2026, 12, 10)) == (D(2026, 11, 1), D(2026, 11, 10))
    assert r("month", "prev", D(2026, 11, 1), D(2026, 11, 30)) == (D(2026, 10, 1), D(2026, 10, 31))
    assert r("month", "prev", D(2026, 3, 1), D(2026, 3, 30)) == (D(2026, 2, 1), D(2026, 2, 28))
    assert r("month", "prev", D(2026, 1, 1), D(2026, 1, 31)) == (D(2025, 12, 1), D(2025, 12, 31))
    assert r("month", "yoy", D(2026, 12, 1), D(2026, 12, 10)) == (D(2025, 12, 1), D(2025, 12, 10))
    assert r("month", "yoy", D(2025, 2, 1), D(2025, 2, 28)) == (D(2024, 2, 1), D(2024, 2, 29))


def test_year_yoy():
    assert r("year", "yoy", D(2026, 1, 1), D(2026, 12, 10)) == (D(2025, 1, 1), D(2025, 12, 10))
    assert r("year", "yoy", D(2025, 1, 1), D(2025, 12, 31)) == (D(2024, 1, 1), D(2024, 12, 31))


def test_range_yoy_calendar_dates():
    assert r("range", "yoy", D(2026, 12, 3), D(2026, 12, 9)) == (D(2025, 12, 3), D(2025, 12, 9))
    assert r("range", "yoy", D(2028, 2, 20), D(2028, 2, 29)) == (D(2027, 2, 20), D(2027, 2, 28))


def test_prev_hidden_for_year_and_range():
    for u in ("year", "range"):
        with pytest.raises(ValueError):
            sp.compare_range(u, "prev", D(2026, 1, 1), D(2026, 1, 5))


def test_probe_window():
    assert sp.probe_window("day", "prev", D(2026, 12, 7)) == (D(2026, 11, 9), D(2026, 11, 30))
    assert sp.probe_window("day", "yoy", D(2026, 12, 7)) == (D(2025, 12, 8), D(2025, 12, 8))
    assert sp.probe_window("week", "prev", D(2026, 12, 7)) is None
