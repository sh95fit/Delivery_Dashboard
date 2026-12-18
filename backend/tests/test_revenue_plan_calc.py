"""[P8-0b-7] 순매출 예상 — 요일별"""
from datetime import date

from app.services import revenue_plan_calc as rp

T = date(2026, 12, 17)


def test_weekday_split():
    actual = {date(2026, 12, d): (100 if date(2026, 12, d).weekday() < 5 else 30)
              for d in range(1, 18) if date(2026, 12, d).weekday() != 6}
    r = rp.plan(actual, [date(2026, 12, 19), date(2026, 12, 21)], T)   # 토 · 월
    assert r["by_day"] == {"2026-12-19": 30, "2026-12-21": 100} and r["total"] == 130


def test_fallback_group():
    r = rp.plan({date(2026, 12, 1): 100, date(2026, 12, 2): 200}, [date(2026, 12, 21)], T)
    assert r["by_day"]["2026-12-21"] == 150 and "평일" in r["basis"][0]["how"]


def test_future_and_zero_ignored():
    r = rp.plan({date(2026, 12, 18): 999, date(2026, 12, 1): 0}, [date(2026, 12, 21)], T)
    assert r["total"] == 0 and r["samples"] == 0
