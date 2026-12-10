"""[P7-2c] 매출 관리 비교 기간 - 순수 함수 (DB 없음 -> 단위 테스트 대상). 규칙 = ANALYTICS.md '비교 기간'.

unit = 화면 기간 단위(PeriodPicker: day/week/month/year/range), cmp = prev(이전 기간) / yoy(전년 동기)
- 일   prev: 직전 같은 요일 영업일. 휴무(달력)·판매 0원이면 그 전 같은 요일 (최대 4주)   yoy: 364일 전 (휴무면 표시)
- 주   prev: 지난주 같은 요일 범위                                                   yoy: 364일 전 같은 요일 범위
- 월   prev: 진행 중이면 전월 1일~같은 날짜(말일 초과 시 말일), 끝난 달이면 전월 전체     yoy: 1년 전 같은 월, 같은 규칙
- 연   prev: 없음                                                                   yoy: 1년 전 1/1~같은 날짜 (끝난 해는 전체)
- 직접 prev: 없음                                                                   yoy: 1년 전 같은 날짜 범위
closed(d) -> 휴무 사유 문자열 | None(영업). 일 단위에서만 사용.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta

UNITS = ("day", "week", "month", "year", "range")
CMPS = ("prev", "yoy")
DAY_WEEKS = 4
YOY_DAYS = 364


def check(unit: str, cmp: str) -> None:
    if unit not in UNITS:
        raise ValueError("기간 단위는 일·주·월·연·기간 중 하나입니다")
    if cmp not in CMPS:
        raise ValueError("비교는 이전 기간·전년 동기 중 하나입니다")
    if cmp == "prev" and unit in ("year", "range"):
        raise ValueError("연·직접 기간은 전년 동기만 비교할 수 있습니다")


def _clamp(y: int, m: int, d: int) -> date:
    return date(y, m, min(d, calendar.monthrange(y, m)[1]))


def _year_back(d: date) -> date:
    return _clamp(d.year - 1, d.month, d.day)


def _out(a, b, label, skipped=None, closed=None, found=True) -> dict:
    return {"from": a, "to": b, "label": label, "skipped": list(skipped or []), "closed": closed, "found": found}


def probe_window(unit: str, cmp: str, frm: date):
    """휴무 판단에 필요한 날짜 범위 (일 단위만). 없으면 None."""
    if unit != "day":
        return None
    if cmp == "yoy":
        d = frm - timedelta(days=YOY_DAYS)
        return d, d
    return frm - timedelta(days=7 * DAY_WEEKS), frm - timedelta(days=7)


def compare_range(unit: str, cmp: str, frm: date, to: date, closed=None) -> dict:
    check(unit, cmp)
    if to < frm:
        raise ValueError("조회 종료일이 시작일보다 빠릅니다")
    cl = closed or (lambda d: None)
    label = "비교" if cmp == "prev" else "전년"
    if unit == "day":
        if cmp == "yoy":
            d = frm - timedelta(days=YOY_DAYS)
            return _out(d, d, label, closed=cl(d))
        skipped = []
        for k in range(1, DAY_WEEKS + 1):
            d = frm - timedelta(days=7 * k)
            why = cl(d)
            if why is None:
                return _out(d, d, label, skipped)
            skipped.append({"date": d, "why": why})
        return _out(None, None, label, skipped, found=False)
    if unit == "week":
        k = timedelta(days=7 if cmp == "prev" else YOY_DAYS)
        return _out(frm - k, to - k, label)
    if unit == "month":
        full = to == _clamp(to.year, to.month, 31)
        if cmp == "prev":
            y, m = (frm.year, frm.month - 1) if frm.month > 1 else (frm.year - 1, 12)
        else:
            y, m = frm.year - 1, frm.month
        return _out(date(y, m, 1), _clamp(y, m, 31) if full else _clamp(y, m, to.day), label)
    if unit == "year":
        y = frm.year - 1
        b = date(y, 12, 31) if to == date(to.year, 12, 31) else _clamp(y, to.month, to.day)
        return _out(date(y, 1, 1), b, label)
    return _out(_year_back(frm), _year_back(to), label)
