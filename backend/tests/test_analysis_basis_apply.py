"""[P8-b-1e-2] 노선 이동 반영 · 고객사 판정 · route_moves 괄호 (순수 함수)."""
from datetime import date

from app.services import analysis_basis_calc as bc
from app.services.analysis_calc import ratio


def R(k, net, cost, meals=10):
    return {"key": k, "name": f"노선 {k}", "net_revenue": net, "meals": meals, "cost": cost, "direct": cost,
            "ops": 0, "exc": 0, "stops": 5}


def test_apply_moves_sum_and_unrec():
    rows = [R(8, 1_000_000, 40_000), R(15, 500_000, 30_000)]
    mv = [{"key": 8, "net": -300_000, "meals": -20}, {"key": bc.UNREC_KEY, "net": 200_000, "meals": 13},
          {"key": 15, "net": 100_000, "meals": 7}]
    assert bc.apply_moves(rows, mv) == 3
    by = {r["key"]: r for r in rows}
    assert sum(r["net_revenue"] for r in rows) == 1_500_000
    assert sum(r["cost"] for r in rows) == 70_000
    assert by[8]["net_revenue"] == 700_000 and by[8]["orig_net"] == 1_000_000 and by[8]["moved_net"] == -300_000
    assert by[8]["cost_rate"] == ratio(40_000, 700_000) and by[8]["orig_rate"] == ratio(40_000, 1_000_000)
    u = by[bc.UNREC_KEY]
    assert u["unrec"] and u["cost"] == 0 and u["cost_rate"] is None and u["net_revenue"] == 200_000
    assert u["name"] == bc.UNREC_NAME


def test_apply_moves_empty_and_new_route():
    rows = [R(8, 100, 10)]
    assert bc.apply_moves(rows, []) == 0 and len(rows) == 1
    bc.apply_moves(rows, [{"key": 8, "net": -50, "meals": -1}, {"key": 39, "net": 50, "meals": 1}])
    assert {r["key"] for r in rows} == {8, 39} and sum(r["net_revenue"] for r in rows) == 100


def test_apply_judge_cost_unchanged():
    rows = [R(2924, 21_700_031, 173_669), R(2050, 1_680_000, 535_780), R(7, 100, 10)]
    cnt = bc.apply_judge(rows, {2924: 450_279, 2050: 26_260})
    by = {r["key"]: r for r in rows}
    assert by[2924]["judge"]["state"] == "hold" and by[2050]["judge"]["state"] == "note" and "judge" not in by[7]
    assert cnt == {"hold": 1, "note": 1}
    assert by[2924]["cost"] == 173_669 and by[2924]["dinner_est"] == 450_279


def test_route_moves_cd_ignores_split():
    d = date(2026, 11, 2)
    it = [{"kind": "C", "work_date": d, "account_id": 1, "stop_key": "s", "net": 100, "qty": 2}]
    mv = bc.route_moves(it, {(d, "s"): 8}, {(d, 1): {15: 3}})
    assert {m["key"] for m in mv} == {8, bc.UNREC_KEY} and sum(m["net"] for m in mv) == 0
