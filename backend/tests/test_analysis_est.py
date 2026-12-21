from datetime import date

from app.services import analysis_est_calc as aec

D = date(2026, 11, 5)


def test_split_sum_and_zero():
    assert sum(aec.split(1001, [1, 1, 1])) == 1001
    assert aec.split(10, [0, 0]) == [5, 5]
    assert aec.split(7, []) == []


def test_build_balances():
    est = [{"work_date": D, "manager_key": 14, "manager_name": "최환영", "fuel_proxy": 10000, "fuel_plan": 0, "route_m": 50000},
           {"work_date": D, "manager_key": 15, "manager_name": "염슬기", "fuel_proxy": 0, "fuel_plan": 3000, "route_m": 0}]
    alloc = [
        {"work_date": D, "manager_key": 14, "row_kind": "stop", "account_id": 1, "is_internal": False, "dist_m": 3000},
        {"work_date": D, "manager_key": 14, "row_kind": "stop", "account_id": 2, "is_internal": True, "dist_m": 1000},
        {"work_date": D, "manager_key": 14, "row_kind": "extra", "extra_kind": "return", "account_id": None, "is_internal": False, "dist_m": 1000},
        {"work_date": D, "manager_key": 14, "row_kind": "extra", "extra_kind": "ops_over", "dist_m": 9999},
    ]
    e = aec.build(est, alloc)
    assert e["total"] == 13000 and e["proxy"] == 10000 and e["plan"] == 3000
    assert e["by_acc"] == {1: 6000} and e["internal"] == 2000
    assert e["common"] == 2000 + 3000          # 복귀 몫 + 배분 줄 없는 노선
    assert sum(e["by_acc"].values()) + e["internal"] + e["common"] == e["total"]
    assert sum(e["by_day"].values()) == e["total"]
    assert e["basis"][0]["key"] == 14 and e["basis"][0]["per_km"] == 200
    v = aec.view(e)
    assert v["mgr_diff"] == 0 and v["acc_sum"] == 6000


def test_view_none():
    assert aec.view(None) is None
