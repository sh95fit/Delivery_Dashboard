"""[P8-b-1e-4b] 석식 포함 매출 (표시 전용) 순수 함수."""
from datetime import date

from app.services import analysis_basis_calc as bc


def test_dinner_in_split_and_keys():
    rows = [
        {"work_date": date(2026, 11, 20), "manager_id": 44, "account_id": 2924, "net": 100},
        {"work_date": date(2026, 11, 29), "manager_id": 44, "account_id": 2761, "net": 50},
        {"work_date": date(2026, 12, 1), "manager_id": None, "account_id": 2924, "net": 7},
        {"work_date": date(2026, 11, 2), "manager_id": 14, "account_id": None, "net": 0},
    ]
    d = bc.dinner_in(rows)
    assert (d["legacy"], d["post"], d["total"]) == (150, 7, 157)
    assert d["by_mgr"] == {44: 150, bc.NO_KEY: 7}
    assert d["by_acc"] == {2924: 107, 2761: 50}
    assert sum(d["by_mgr"].values()) == d["total"] == sum(d["by_acc"].values())


def test_dinner_text():
    assert bc.dinner_text(None) is None
    assert bc.dinner_text({"total": 0}) is None
    t = bc.dinner_text({"legacy": 1000, "post": 0, "total": 1000}, "lunch")
    assert "1,000원" in t and "중식 탭" in t and "누락" not in t
    assert "누락" in bc.dinner_text({"legacy": 0, "post": 5, "total": 5})
