"""[P8-0a] 물류비 스냅샷 순수 함수 (DB 없음, 단위 테스트 대상)."""
from __future__ import annotations

import calendar
from datetime import date, timedelta

VERSION = "p8-0b-6"   # [P8-0b-6] 참고 칸 fuel_proxy(추정)·fuel_plan(예상) · [P8-0b-5c] 운행일 기준 배분 — 저장 내용이 바뀌면 올림
COST_KEYS = ("labor", "labor_est", "ot_expected", "incentive", "extras", "vat", "vehicle", "fuel", "fuel_est")
REF_KEYS = ("ncp_fuel", "calc_fuel", "route_m", "route_ms", "cancel_loss", "fuel_ev", "fuel_proxy", "fuel_plan")
NO_MANAGER = -1          # PK에 NULL 불가 → 계정 미지정 = -1


def month_first(v) -> date:
    if isinstance(v, date):
        return v.replace(day=1)
    y, m = str(v)[:7].split("-")
    return date(int(y), int(m), 1)


def month_last(first: date) -> date:
    return first.replace(day=calendar.monthrange(first.year, first.month)[1])


def months_between(a, b) -> list[date]:
    a, b = month_first(a), month_first(b)
    if b < a:
        raise ValueError("끝 달이 시작 달보다 빠릅니다")
    out, cur = [], a
    while cur <= b:
        out.append(cur)
        cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
    return out


def save_range(first: date, today: date) -> tuple[date, date] | None:
    """한 달 전체(이번 달은 오늘까지). 미래 달 = None."""
    if first > today:
        return None
    return first, min(month_last(first), today)


def is_fresh(first: date, today: date) -> bool:
    """이번 달·지난달 = 근무 기록·주유·마감이 늦게 들어옴."""
    prev = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    return first >= prev


def needs_save(first: date, saved: dict | None, today: date, force: bool = False) -> bool:
    if first > today:
        return False
    if force or not saved:
        return True
    if saved.get("version") != VERSION:
        return True
    return is_fresh(first, today) and (saved.get("saved_on") or date.min) < today


def rows_of(cells: list[dict]) -> list[dict]:
    out = []
    for c in cells:
        mid = c.get("manager_id")
        out.append({
            "work_date": date.fromisoformat(str(c["date"])[:10]),
            "manager_key": NO_MANAGER if mid is None else int(mid),
            "manager_id": mid, "manager_name": c.get("manager_name"),
            **{k: int(c.get(k) or 0) for k in COST_KEYS + REF_KEYS},
            "cost_total": int(c.get("cost_total") or 0),
            "net_revenue_ref": int(c.get("net_revenue") or 0),
        })
    return out


def check(rows: list[dict], totals: dict) -> dict:
    """계정×일 합 − 물류비 합계. 빈 dict = 정상."""
    out = {}
    for k in COST_KEYS + ("cost_total",):
        d = sum(r[k] for r in rows) - int(totals.get(k) or 0)
        if d:
            out[k] = d
    return out


def diff_rows(saved: list[dict], new: list[dict]) -> int:
    """[P8-0c-1] 저장본 vs 지금 계산 — 값이 다른 (날짜, 계정, 칸) 수. 0 = 그대로.
    지난 달에 나중에 들어온 입력(차량 기간 비용·주유·담당 지정 등)을 찾아 다시 저장하는 데 씀."""
    keys = COST_KEYS + REF_KEYS + ("cost_total", "net_revenue_ref")   # [P8-0c-3] 매출 변경도 감지

    def idx(rows):
        return {(r["work_date"], int(r["manager_key"])): r for r in rows}

    a, b = idx(saved), idx(new)
    n = 0
    for k in a.keys() | b.keys():
        x, y = a.get(k) or {}, b.get(k) or {}
        n += sum(1 for c in keys if int(x.get(c) or 0) != int(y.get(c) or 0))
    return n
