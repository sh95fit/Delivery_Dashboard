from datetime import date

import pytest

from app.services import analysis_calc as ac

ALLOC = [
    {"work_date": date(2026, 11, 2), "manager_key": 7, "row_kind": "stop", "extra_kind": None, "account_id": 10,
     "meal": "lunch", "is_internal": False, "n": 3, "cost_total": 9000},
    {"work_date": date(2026, 11, 2), "manager_key": 7, "row_kind": "stop", "extra_kind": None, "account_id": 99,
     "meal": "lunch", "is_internal": True, "n": 1, "cost_total": 2000},
    {"work_date": date(2026, 11, 2), "manager_key": 7, "row_kind": "stop", "extra_kind": None, "account_id": 11,
     "meal": "dinner", "is_internal": False, "n": 1, "cost_total": 4000},
    {"work_date": date(2026, 11, 2), "manager_key": 7, "row_kind": "extra", "extra_kind": "return", "account_id": None,
     "meal": None, "is_internal": False, "n": 1, "cost_total": 1000},
]
STOPS = [
    {"work_date": date(2026, 11, 2), "manager_id": 7, "account_id": 10, "is_internal": False, "net_revenue": 50000},
    {"work_date": date(2026, 11, 2), "manager_id": 7, "account_id": 99, "is_internal": True, "net_revenue": 0},
]


def test_clip():
    a, b, notes = ac.clip(date(2026, 8, 1), date(2026, 12, 31), date(2026, 12, 15))
    assert (a, b) == (date(2026, 9, 1), date(2026, 12, 13)) and len(notes) == 2
    with pytest.raises(ValueError):
        ac.clip(date(2026, 7, 1), date(2026, 8, 31), date(2026, 12, 15))


def test_cost_summary_meal():
    s = ac.cost_summary(ALLOC, "all")
    assert s["alloc_total"] == 16000 and s["internal_cost"] == 2000 and s["extras"][0]["label"] == "복귀"
    l = ac.cost_summary(ALLOC, "lunch")
    assert l["alloc_total"] == 11000 and l["extra_cost"] == 0


def test_cards_gap():
    c = ac.cards({"net_revenue": 50000, "stops": 4, "meals": 10}, 16000, ac.cost_summary(ALLOC, "all"), "all")
    assert c["alloc_gap"] == 0 and c["contribution"] == 34000 and c["cost_per_meal"] == 1600


def test_rank_accounts_excludes_internal_and_extras():
    rows = {r["key"]: r for r in ac.rank_accounts(STOPS, ALLOC, "all")}
    assert 99 not in rows and rows[10]["cost"] == 9000 and rows[11]["cost"] == 4000


def test_rank_managers_with_extras():
    r = ac.rank_managers(STOPS, ALLOC, "all", {7: "A"})[0]
    assert r["stop_cost"] == 15000 and r["extra_cost"] == 1000 and r["cost"] == 16000 and r["internal_cost"] == 2000


def test_extra_no_meal_p8a2():
    from app.services.analysis_calc import extra_no_meal
    alloc = [
        {"row_kind": "stop", "meal": None, "cost_total": 100},
        {"row_kind": "extra", "meal": None, "cost_total": 30},
        {"row_kind": "extra", "meal": "", "cost_total": 5},
        {"row_kind": "extra", "meal": "lunch", "cost_total": 7},
    ]
    assert extra_no_meal(alloc) == 35
    assert extra_no_meal([]) == 0


def test_account_detail_p8a3():
    d = date(2026, 11, 2)
    rows = [
        {"work_date": d, "manager_key": 7, "stop_key": "s1", "flags": ["detour_maybe", "long_gap"],
         "drive_ms": 60000, "dwell_ms": 120000, "extra_ms": 1800000, "entry_ms": 0, "dist_m": 500, "entry_m": 0,
         "time_cost": 5000, "veh_cost": 0, "fuel_cost": 100, "inc_cost": 0, "cost_total": 5100, "meals": 10},
        {"work_date": d, "manager_key": 7, "stop_key": "s2", "flags": ["cancelled"], "cost_total": 0},
    ]
    gaps = [{"work_date": d, "manager_key": 7, "ref_stop_key": "s1", "extra_ms": 600000, "cost_total": 900}]
    x = ac.account_detail(rows, gaps)
    top = x["rows"][0]
    assert top["main"] == "특이 시간" and top["gap_cost"] == 900 and x["rows"][1]["main"] == "취소"
    s = x["summary"]
    assert s["cost"] == 5100 and s["n"] == 2 and s["cancelled"] == 1 and s["median"] == 5100 and s["gap_cost"] == 900
    f = {e["flag"]: e for e in x["flags"]}
    assert f["long_gap"]["cost"] == 5100 and f["long_gap"]["share"] == 100.0 and f["cancelled"]["n"] == 1
    assert ac.main_factor({"entry_ms": 5, "drive_ms": 1}, []) == "노선 진입"
    assert ac.main_factor({}, ["no_route"]) == "균등 배분"

