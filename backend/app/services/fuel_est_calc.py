"""[P8-0b-6] 유류비 예상·추정 — 순수 함수 (DB 없음). 물류비 합계(cost_total)에 넣지 않는 참고 칸.

- 추정 fuel_proxy (마감된 달): 그달 주유 기록 없는 회사 차량이 운행한 날 = 그날 경로 기준 NAVER 유류비 (전기차 = 충전 단가)
- 예상 fuel_plan (마감 전 달): 차량별 한 달 예상 − 지금까지 입력한 주유 기록 (0 미만 = 0)
  한 달 예상 = 지금까지 운행일 값 + 남은 영업일 × 지금까지 운행 비율 × 운행일 하루 평균 (남은 날 = 가장 많이 운행한 계정)
- 경로 없는 운행일 = 그 차 그달 경로 있는 날 하루 평균
"""
from __future__ import annotations

from collections import Counter
from datetime import date


def _split(total: int, weights: list[int]) -> list[int]:
    """0 이상 정수 total을 가중치대로 (최대 나머지, 합 = total). 가중치 합 0 = 균등."""
    n = len(weights)
    if n == 0 or total <= 0:
        return [0] * n
    w = [max(int(x), 0) for x in weights]
    s = sum(w)
    if s == 0:
        w, s = [1] * n, n
    base = [total * x // s for x in w]
    for i in sorted(range(n), key=lambda i: (-(total * w[i] % s), i))[: total - sum(base)]:
        base[i] += 1
    return base


def run_days(by_day: dict, ncp: dict, t: date) -> dict:
    """by_day = {날짜: {차량: [계정, ...]}} (실제 운행), ncp = {(날짜, 계정): 경로 기준 금액} (경로 있는 것만).
    반환 {(차량, 연, 월): {cells: {(날짜, 계정): 금액}, avg, days, routed}} — 오늘(t)까지만."""
    raw: dict = {}
    for d in sorted(by_day):
        if d > t:
            continue
        for vid, mids in by_day[d].items():
            raw.setdefault((int(vid), d.year, d.month), {})[d] = [(int(m), ncp.get((d, int(m)))) for m in mids]
    out = {}
    for key, days in raw.items():
        routed = [sum(int(v or 0) for _, v in ms) for ms in days.values() if any(v is not None for _, v in ms)]
        avg = round(sum(routed) / len(routed)) if routed else 0
        cells: dict = {}
        for d, ms in days.items():
            if any(v is not None for _, v in ms):
                for m, v in ms:
                    cells[(d, m)] = cells.get((d, m), 0) + int(v or 0)
            else:
                for (m, _), v in zip(ms, _split(avg, [1] * len(ms))):
                    cells[(d, m)] = cells.get((d, m), 0) + v
        out[key] = {"cells": cells, "avg": avg, "days": len(days), "routed": len(routed)}
    return out


def project(run: dict, future_open: list[date], open_past: int) -> dict:
    """마감 전 달 한 달 예상 {(날짜, 계정): 금액}."""
    cells = dict(run["cells"])
    if future_open and run["avg"] and open_past and cells:
        rate = min(run["days"] / open_past, 1.0)
        fut = round(run["avg"] * rate * len(future_open))
        mid = Counter(m for (_, m) in run["cells"]).most_common(1)[0][0]
        for d, v in zip(future_open, _split(fut, [1] * len(future_open))):
            if v:
                cells[(d, mid)] = cells.get((d, mid), 0) + v
    return cells


def top_up(plan: dict, recorded: int) -> tuple[dict, int]:
    """(예상 − 기록, 0 미만 = 0)을 예상 금액 비중으로 나눔 → ({(날짜, 계정): 금액}, 한 달 예상 합계)."""
    total = sum(plan.values())
    extra = max(0, total - int(recorded or 0))
    keys = sorted(plan)
    return {k: v for k, v in zip(keys, _split(extra, [plan[k] for k in keys])) if v}, total
# END fuel_est_calc.py
