"""S3-P1b-2b 주유 기록 계산 순수 함수 (DB 없음 → 단위 테스트 대상).

- 공급가액·부가세를 비우면 합계 ÷ 1.1 (원 단위 반올림, 144,000 → 130,909 + 13,091)
- 비용 = 부가세 공제 차량은 공급가액, 불공제 차량은 합계
- 그달 차량별 금액을 그달 영업일로 나눔 (나머지 원은 앞 날짜부터). 영업일이 없으면 달력 일수
- [P8-0b-4] weights(차량별 날짜 가중치 = 경로 거리)가 있는 차량은 거리 비중으로 나눔 (차량 월 합계 불변)
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from app.services.business_days import split_over
from app.services.logistics_calc import supply_of


def month_bounds(month: str) -> tuple[date, date]:
    """'2026-09' → (2026-09-01, 2026-09-30)."""
    try:
        y, m = (int(x) for x in str(month).split("-")[:2])
        first = date(y, m, 1)
    except (ValueError, TypeError) as exc:
        raise ValueError("월은 2026-09 형식으로 입력하세요") from exc
    return first, first.replace(day=calendar.monthrange(y, m)[1])


def days_between(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def amounts(total, supply=None, vat=None) -> tuple[int, int, int]:
    """(합계, 공급가액, 부가세). 둘 다 비우면 자동, 하나만 있으면 나머지 = 합계 - 입력값."""
    total = int(total or 0)
    if total <= 0:
        raise ValueError("합계 금액을 입력하세요")
    if supply is None and vat is None:
        supply = supply_of(total)
        vat = total - supply
    elif vat is None:
        supply = int(supply)
        vat = total - supply
    elif supply is None:
        vat = int(vat)
        supply = total - vat
    else:
        supply, vat = int(supply), int(vat)
        if supply + vat != total:
            raise ValueError(f"공급가액 {supply:,}원 + 부가세 {vat:,}원 = {supply + vat:,}원이 합계 {total:,}원과 다릅니다")
    if supply < 0 or vat < 0:
        raise ValueError("공급가액·부가세는 합계보다 클 수 없습니다")
    return total, supply, vat


def log_cost(row: dict, deductible: bool) -> int:
    """물류비에 넣을 금액. 공제 차량 = 공급가액, 불공제 차량 = 합계."""
    return int(row["supply_amount"]) if deductible else int(row["total_amount"])


def split_weighted(amount: int, weights: dict[date, int]) -> dict[date, int]:
    """[P8-0b-4] 금액을 날짜별 가중치 비중으로 (정수, 큰 나머지 순 1원씩 → 합계 = amount)."""
    amount = int(amount or 0)
    w = {d: int(v) for d, v in (weights or {}).items() if v and int(v) > 0}
    tot = sum(w.values())
    if amount <= 0 or tot <= 0:
        return {}
    days = sorted(w)
    out = {d: amount * w[d] // tot for d in days}
    rem = amount - sum(out.values())
    for d in sorted(days, key=lambda d: (-(amount * w[d] % tot), d))[:rem]:
        out[d] += 1
    return out


def day_weights(dist: dict[int, dict[date, int]], used: dict[int, list[date]]) -> dict[int, dict[date, int]]:
    """[P8-0b-4] 차량별 날짜 가중치 = 그날 경로 거리(m). 운행했는데 경로 없는 날 = 그 차 그달 기록일 중앙값.
    [P8-0b-5] 경로 기록이 하나도 없는 차량 = 운행일 균등(가중치 1). 운행일도 없으면 빈 dict (→ 영업일 균등)."""
    out: dict[int, dict[date, int]] = {}
    for vid in set(dist) | set(used):
        rec = {d: int(m) for d, m in (dist.get(vid) or {}).items() if m and int(m) > 0}
        w = dict(rec)
        if rec:
            vals = sorted(rec.values())
            med = vals[len(vals) // 2]
            for d in used.get(vid, ()):
                w.setdefault(d, med)
        else:
            w = {d: 1 for d in used.get(vid, ())}   # [P8-0b-5]
        out[vid] = w
    return out


def group_operated(active, vehicle_of) -> tuple[dict[date, dict[int, list[int]]], list[tuple[date, int]]]:
    """[P8-0b-5] 운행 (날짜, 계정) 목록 → ({날짜: {차량: [계정, ...]}}, 차량을 못 찾은 (날짜, 계정)).
    vehicle_of(날짜, 계정) → 차량 id 또는 None (자차·미판정)."""
    by_day: dict[date, dict[int, list[int]]] = {}
    nov: list[tuple[date, int]] = []
    for d, mid in sorted(active):
        vid = vehicle_of(d, mid)
        if vid:
            by_day.setdefault(d, {}).setdefault(int(vid), []).append(mid)
        else:
            nov.append((d, mid))
    return by_day, nov


def operated_dist(by_day: dict[date, dict[int, list[int]]], dist: dict[tuple[date, int], int]
                  ) -> tuple[dict[int, dict[date, int]], dict[int, list[date]]]:
    """[P8-0b-5] → (차량별 {날짜: 그 차로 운행한 계정들의 경로 거리 합}, 차량별 운행일) = day_weights 입력."""
    d_out: dict[int, dict[date, int]] = {}
    used: dict[int, list[date]] = {}
    for d in sorted(by_day):
        for vid, mids in by_day[d].items():
            used.setdefault(vid, []).append(d)
            m = sum(int(dist.get((d, x), 0)) for x in mids)
            if m > 0:
                d_out.setdefault(vid, {})[d] = m
    return d_out, used


def allocate_month(amount_by_vehicle: dict[int, int], open_days: list[date],
                   first: date, last: date, weights: dict[int, dict[date, int]] | None = None
                   ) -> dict[date, dict[int, int]]:
    """차량별 한 달 금액 → {날짜: {차량: 금액}}. 차량마다 합계가 그대로 유지됨.
    [P8-0b-4] weights에 가중치가 있는 차량 = 거리 비중, 없는 차량 = 영업일 균등 (기존과 같음)."""
    days = sorted(open_days) or days_between(first, last)
    out: dict[date, dict[int, int]] = {}
    for vid, amt in amount_by_vehicle.items():
        if not amt:
            continue
        w = (weights or {}).get(vid)
        parts = split_weighted(int(amt), w) if w else split_over(int(amt), days)
        for d, v in parts.items():
            if v:
                day = out.setdefault(d, {})
                day[vid] = day.get(vid, 0) + v
    return out
