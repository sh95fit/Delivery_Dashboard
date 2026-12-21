from datetime import date, datetime, timezone

from app.services import cost_facts_calc as cc
from app.services import facts_schedule as fs

M = date(2026, 10, 1)


def t(h):
    return datetime(2026, 12, 21, h, tzinfo=timezone.utc)


def _m(**kw):
    return {"month": M, "saved_at": t(1), "alloc_version": "v", "alloc_saved_at": t(2), **kw}


def test_alloc_after_revenue_resave():
    assert fs.alloc_targets([_m(rev_saved_at=t(3))], "v", date(2026, 9, 1)) == [M]


def test_alloc_revenue_older():
    assert fs.alloc_targets([_m(rev_saved_at=t(1))], "v", date(2026, 9, 1)) == []


def test_alloc_without_revenue_key():
    assert fs.alloc_targets([_m()], "v", date(2026, 9, 1)) == []


def test_stale_days_newest_first():
    d1, d2, d3 = date(2026, 8, 1), date(2026, 8, 2), date(2026, 8, 3)
    assert fs.stale_days([d1, d2, d3], {d1: 100, d2: 50, d3: 0}, {d1: 100, d2: 70}) == [d2]
    assert fs.stale_days([d1, d3], {d1: 10}, {}) == [d1]


def test_diff_net_revenue():
    base = {"work_date": date(2026, 10, 5), "manager_key": 1,
            **{k: 0 for k in cc.COST_KEYS + cc.REF_KEYS}, "cost_total": 0}
    assert cc.diff_rows([{**base, "net_revenue_ref": 100}], [{**base, "net_revenue_ref": 120}]) == 1
