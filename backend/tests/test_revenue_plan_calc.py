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


def test_subst_holiday_ratio():
    """[P8-0b-12] 10-05 개천절 대체 휴일 = 월요일 평균 × 0.35"""
    actual = {date(2026, 9, d): 100 for d in (7, 14, 21, 28)}
    r = rp.plan(actual, [date(2026, 10, 5)], date(2026, 10, 4))
    assert r["by_day"]["2026-10-05"] == 35 and "대체공휴일" in r["basis"][0]["how"]


def test_subst_excluded_from_samples():
    """[P8-0b-12] 08-17 광복절 대체 휴일 실적은 월요일 평균에서 뺌"""
    actual = {date(2026, 8, 3): 100, date(2026, 8, 10): 100, date(2026, 8, 17): 35, date(2026, 8, 24): 100}
    r = rp.plan(actual, [date(2026, 8, 31)], date(2026, 8, 30))
    assert r["by_day"]["2026-08-31"] == 100 and r["subst_skipped"] == 1
