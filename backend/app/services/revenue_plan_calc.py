"""[P8-0b-7] 순매출 예상 — 순수 함수 (DB 없음). 물류비 화면 '예상 포함' 전용, 합계·저장 영향 없음.

남은 영업일을 하루씩 요일별 최근 실적 평균으로 채운다 (토요일은 노선이 적어 평일과 따로 봄).
우선순위: 이번 달 같은 요일(2일 이상) → 최근 28일 같은 요일(2일 이상) → 평일/토요일 묶음 → 전체
표본 = 실제 배송된 영업일 순매출 (예상 날·0원 제외, 호출 쪽에서 거름)
[P8-0b-12] 대체공휴일(규칙상 영업) = 같은 요일 평균 × SUBST_RATIO. 표본에서도 뺌 (평소 요일 평균을 끌어내리지 않게).
  측정 2026-12-21 (순매출 ÷ 같은 요일 직전 4주 평균): 03-02 0.35 · 05-25 0.34 · 08-17 0.36 · 10-05 0.36
  공휴일 전날·다음날·12-24·12-31 = 0.86~1.13 (대부분 0.95~1.08) → 보정 안 함
"""
from __future__ import annotations

from datetime import date

from app.services.business_days import holiday_name

WINDOW_DAYS = 28
MIN_SAMPLES = 2
SUBST_RATIO = 0.35
WD = "월화수목금토일"
_GL = {"wk": "평일", "sat": "토요일", "sun": "일요일"}


def _grp(w: int) -> str:
    return "sat" if w == 5 else ("sun" if w == 6 else "wk")


def is_subst(d: date) -> bool:
    """[P8-0b-12] 대체공휴일만 있는 날 (규칙상 영업, 매출은 평소의 약 35%)."""
    n = holiday_name(d)
    parts = [x.strip() for x in str(n).split(";") if x.strip()] if n else []
    return bool(parts) and all("대체" in x for x in parts)


def plan(actual: dict, future_open: list, t: date) -> dict:
    """actual = {날짜: 순매출}, future_open = 오늘 이후 영업일 → {by_day{iso: 금액}, total, basis[], samples, subst_skipped}"""
    pos = {d: int(v) for d, v in actual.items() if d <= t and int(v or 0) > 0}
    vals = {d: v for d, v in pos.items() if not is_subst(d)}
    allv = list(vals.values())
    out: dict = {}
    basis: dict = {}
    for d in sorted(future_open):
        w = d.weekday()
        same_m = [v for x, v in vals.items() if x.weekday() == w and (x.year, x.month) == (d.year, d.month)]
        same = [v for x, v in vals.items() if x.weekday() == w]
        grp = [v for x, v in vals.items() if _grp(x.weekday()) == _grp(w)]
        if len(same_m) >= MIN_SAMPLES:
            xs, how = same_m, f"이번 달 {WD[w]}요일"
        elif len(same) >= MIN_SAMPLES:
            xs, how = same, f"최근 {WINDOW_DAYS}일 {WD[w]}요일"
        elif grp:
            xs, how = grp, f"최근 {WINDOW_DAYS}일 {_GL[_grp(w)]}"
        else:
            xs, how = allv, f"최근 {WINDOW_DAYS}일 전체"
        a = int(sum(xs) / len(xs) + 0.5) if xs else 0
        sub = is_subst(d)
        if sub:
            a = int(a * SUBST_RATIO + 0.5)
        out[d.isoformat()] = a
        label = (f"{how} {len(xs)}일 평균" if xs else "실적 없음") + (f" × 대체공휴일 {SUBST_RATIO}" if sub else "")
        b = basis.setdefault((w, how, sub), {"wd": WD[w], "how": label, "avg": a, "days": 0})
        b["days"] += 1
    return {"by_day": out, "total": sum(out.values()), "basis": list(basis.values()), "samples": len(vals),
            "subst_skipped": len(pos) - len(vals), "window": None}
# END revenue_plan_calc.py
