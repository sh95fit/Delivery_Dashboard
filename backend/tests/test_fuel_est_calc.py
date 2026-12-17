"""[P8-0b-6] 유류비 예상·추정 순수 함수"""
from datetime import date

from app.services import fuel_est_calc as fe


def D(n):
    return date(2026, 11, n)


def test_run_days_fill_avg():
    by_day = {D(2): {3: [14]}, D(3): {3: [14]}, D(4): {3: [14]}}
    r = fe.run_days(by_day, {(D(2), 14): 1000, (D(3), 14): 3000}, D(30))[(3, 2026, 11)]
    assert (r["avg"], r["days"], r["routed"]) == (2000, 3, 2)
    assert r["cells"][(D(4), 14)] == 2000 and sum(r["cells"].values()) == 6000


def test_run_days_until_today():
    r = fe.run_days({D(2): {3: [14]}, D(20): {3: [14]}}, {(D(2), 14): 500}, D(10))[(3, 2026, 11)]
    assert r["days"] == 1


def test_project_and_top_up():
    run = {"cells": {(D(2), 14): 1000, (D(3), 14): 3000}, "avg": 2000, "days": 2, "routed": 2}
    plan = fe.project(run, [D(28), D(30)], 4)          # 운행 비율 2/4 → 2000 × 0.5 × 2 = 2000
    assert sum(plan.values()) == 6000
    extra, total = fe.top_up(plan, 2500)
    assert total == 6000 and sum(extra.values()) == 3500
    assert fe.top_up(plan, 9000)[0] == {}
