"""[P8-0a] 물류비 스냅샷 순수 함수"""
from datetime import date

import pytest

from app.services import cost_facts_calc as cc


def test_months_between():
    assert cc.months_between("2025-12", "2026-02") == [date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]


def test_save_range():
    t = date(2026, 12, 9)
    assert cc.save_range(date(2026, 12, 1), t) == (date(2026, 12, 1), t)
    assert cc.save_range(date(2026, 11, 1), t) == (date(2026, 11, 1), date(2026, 11, 30))
    assert cc.save_range(date(2027, 1, 1), t) is None


def test_needs_save():
    t = date(2026, 12, 9)
    old = {"version": cc.VERSION, "saved_on": date(2026, 12, 1)}
    assert cc.needs_save(date(2026, 10, 1), None, t)
    assert not cc.needs_save(date(2026, 10, 1), old, t)
    assert cc.needs_save(date(2026, 11, 1), old, t)
    assert not cc.needs_save(date(2026, 11, 1), {**old, "saved_on": t}, t)
    assert cc.needs_save(date(2026, 10, 1), {**old, "version": "x"}, t)
    assert cc.needs_save(date(2026, 10, 1), old, t, force=True)


def test_rows_and_check():
    cells = [
        {"date": "2026-12-01", "manager_id": None, "manager_name": "계정 미지정", "labor": 100, "vehicle": 50, "cost_total": 150},
        {"date": "2026-12-01", "manager_id": 7, "manager_name": "A", "labor": 10, "cost_total": 10, "net_revenue": 500, "route_m": 1000},
    ]
    rows = cc.rows_of(cells)
    assert [r["manager_key"] for r in rows] == [-1, 7]
    assert rows[1]["net_revenue_ref"] == 500 and rows[1]["route_m"] == 1000
    totals = {"labor": 110, "vehicle": 50, "cost_total": 160}
    assert cc.check(rows, totals) == {}
    assert cc.check(rows, {**totals, "labor": 111}) == {"labor": -1}


def test_keys_match_logistics():
    pytest.importorskip("starlette")
    from app.services import logistics_service as ls
    assert cc.COST_KEYS == ls.COST_KEYS and cc.REF_KEYS == ls.REF_KEYS
