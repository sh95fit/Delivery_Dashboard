"""[P8-a-20] 분석 산출 상세 순수 함수."""
from app.services import analysis_explain_calc as ec


def _r(kind, cost, **kw):
    base = {"row_kind": "stop" if kind == "direct" else "extra", "extra_kind": None if kind == "direct" else kind,
            "n": 1, "cost_total": cost, "labor": cost}
    base.update(kw)
    return base


def test_matrix_parts_and_gap():
    m = ec.matrix([_r("long_gap", 9, labor=8), _r("direct", 100, labor=70, incentive=10, fuel=20),
                   _r("return", 50, labor=40, fuel=10)])
    assert [x["kind"] for x in m] == ["direct", "return", "long_gap"]
    assert m[0]["time"] == 70 and m[0]["fuel"] == 20 and m[0]["gap"] == 0
    assert m[2]["gap"] == 1 and m[2]["group"] == "exc"


def test_moved_and_cap_list():
    alloc = [{"work_date": "2026-12-01", "manager_key": 7, "row_kind": "stop", "extra_kind": None, "cost_total": 100},
             {"work_date": "2026-12-01", "manager_key": 7, "row_kind": "extra", "extra_kind": "off_route", "cost_total": 150},
             {"work_date": "2026-12-01", "manager_key": 7, "row_kind": "extra", "extra_kind": "ops_over", "cost_total": 50}]
    mat = ec.matrix([_r("direct", 100), _r("off_route", 200)])
    assert ec.moved(mat, alloc) == {"off_route": 50}
    assert ec.cap_list(alloc, {7: "조영진"}) == [{"date": "2026-12-01", "key": 7, "name": "조영진", "direct": 100,
                                                 "limit": 150, "ops_before": 200, "kept": 150, "over": 50}]


def test_checks_zero():
    mat = ec.matrix([_r("direct", 100), _r("off_route", 200), _r("long_gap", 9)])
    cs = {"direct": 100, "ops": 150, "exc": 59}
    assert all(c["diff"] == 0 for c in ec.checks(mat, {"off_route": 50}, cs, 309))


def test_month_gaps():
    g = ec.month_gaps([
        {"month": "2026-11", "stop_n": 100, "prep_n": 5, "after_n": 5, "incentive": 1000, "cost_total": 10000},
        {"month": "2026-12", "stop_n": 50, "prep_n": 0, "after_n": 0, "labor_est": 4000, "incentive": 0, "cost_total": 8000}])
    assert [x["kind"] for x in g] == ["labor_est", "unmeasured", "incentive"]
    assert g[0]["pct"] == 50.0 and g[2]["amount"] == 500
