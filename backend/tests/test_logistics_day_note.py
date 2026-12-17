"""[P8-0b-5a] 일자별 표 휴무일 표시."""
from datetime import date

from app.services.logistics_calc import day_note


def test_holiday_closed_shows_name():
    n = day_note(date(2026, 12, 25), False)   # 금요일 · 성탄절
    assert n and n != "지정 휴무"


def test_plain_sunday_none():
    assert day_note(date(2026, 12, 20), False) is None


def test_designated_closed_weekday():
    assert day_note(date(2026, 12, 16), False) == "지정 휴무"


def test_open_plain_weekday_none():
    assert day_note(date(2026, 12, 16), True) is None
