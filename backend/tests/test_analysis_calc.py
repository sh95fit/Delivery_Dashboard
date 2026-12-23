from datetime import date

import pytest

from app.services import analysis_calc as ac

D = date(2026, 11, 2)
ALLOC = [
    {"work_date": D, "manager_key": 7, "row_kind": "stop", "extra_kind": None, "account_id": 10,
     "meal": "lunch", "is_internal": False, "n": 3, "cost_total": 9000, "dist_m": 3000, "drive_ms": 600000, "fuel": 300},
    {"work_date": D, "manager_key": 7, "row_kind": "stop", "extra_kind": None, "account_id": 99,
     "meal": "lunch", "is_internal": True, "n": 1, "cost_total": 2000},
    {"work_date": D, "manager_key": 7, "row_kind": "stop", "extra_kind": None, "account_id": 11,
     "meal": "dinner", "is_internal": False, "n": 1, "cost_total": 4000},
    {"work_date": D, "manager_key": 7, "row_kind": "extra", "extra_kind": "return", "account_id": None,
     "meal": None, "is_internal": False, "n": 1, "cost_total": 1000, "dist_m": 2000, "extra_ms": 300000},
    {"work_date": D, "manager_key": 7, "row_kind": "extra", "extra_kind": "long_gap", "account_id": None,
     "meal": "lunch", "is_internal": False, "n": 1, "cost_total": 500},
]
STOPS = [
    {"work_date": D, "manager_id": 7, "account_id": 10, "is_internal": False, "net_revenue": 50000},
    {"work_date": D, "manager_id": 7, "account_id": 99, "is_internal": True, "net_revenue": 0},
]


def test_clip():
    a, b, notes = ac.clip(date(2026, 8, 1), date(2026, 12, 31), date(2026, 12, 15))
    assert (a, b) == (date(2026, 9, 1), date(2026, 12, 14)) and len(notes) == 2   # [P8-b-2a-1] 오늘 − 1일
    assert ac.clip(date(2026, 12, 1), date(2026, 12, 31), date(2026, 12, 15), date(2026, 12, 12))[1] == date(2026, 12, 12)
    with pytest.raises(ValueError):
        ac.clip(date(2026, 7, 1), date(2026, 8, 31), date(2026, 12, 15))


def test_common_shares_by_direct_weight():
    sh, un = ac.common_shares(ALLOC)
    assert [sum(s.values()) for s in sh[:3]] == [600, 133, 267] and un == {}
    _, un2 = ac.common_shares([{"work_date": D, "manager_key": 8, "row_kind": "extra", "extra_kind": "prep",
                                "meal": None, "n": 1, "cost_total": 70}])
    assert un2 == {8: {"prep": 70}}


def test_cost_summary_groups_and_meal():
    s = ac.cost_summary(ALLOC, "all")
    assert (s["direct"], s["ops"], s["exc"], s["total"]) == (15000, 1000, 500, 16500)
    assert s["dist_m"] == 5000 and s["fuel"] == 300
    l = ac.cost_summary(ALLOC, "lunch")
    assert (l["direct"], l["ops"], l["exc"], l["total"]) == (11000, 733, 500, 12233)
    assert ac.cost_summary(ALLOC, "dinner")["total"] == 4267


def test_cards_units():
    c = ac.cards({"net_revenue": 50000, "stops": 4, "meals": 10}, 16500, ac.cost_summary(ALLOC, "all"), "all")
    assert (c["unit_total"], c["unit_normal"], c["unit_direct"]) == (4125, 4000, 3750)
    assert c["alloc_gap"] == 0 and c["contribution"] == 33500 and c["internal_cost"] == 2133


def test_rank_sums():
    m = ac.rank_managers(STOPS, ALLOC, "all", {7: "A"})[0]
    assert m["cost"] == 16500 and m["exc"] == 500 and m["ops"] == 1000
    rows = {r["key"]: r for r in ac.rank_accounts(STOPS, ALLOC, "all")}
    assert 99 not in rows and rows[10]["cost"] == 9600 and rows[10]["direct"] == 9000 and rows[11]["cost"] == 4267
    assert rows[10]["dist_km"] == 3.0 and rows[10]["unit_direct"] == 3000


def test_account_detail_basis():
    rows = [
        {"work_date": D, "manager_key": 7, "stop_key": "s1", "meal": "lunch", "flags": ["detour_maybe", "long_gap"],
         "drive_ms": 60000, "dwell_ms": 120000, "extra_ms": 1800000, "entry_ms": 0, "dist_m": 500, "entry_m": 0,
         "time_cost": 5000, "veh_cost": 0, "fuel_cost": 100, "inc_cost": 0, "cost_total": 5100, "meals": 10},
        {"work_date": D, "manager_key": 7, "stop_key": "s2", "meal": "lunch", "flags": ["cancelled"], "cost_total": 0},
    ]
    gaps = [{"work_date": D, "manager_key": 7, "ref_stop_key": "s1", "extra_ms": 600000, "cost_total": 900}]
    bases = [{"work_date": D, "manager_key": 7, "time_cost": 6000, "time_w": 3600000, "dist_w": 1000,
              "fuel_cost": 200, "inc_cost": 300, "live_n": 3}]
    x = ac.account_detail(rows, gaps, bases, {(D.isoformat(), 7, "lunch"): [510, 5100]})
    top = x["rows"][0]
    assert top["main"] == "추가 소요" and top["gap_cost"] == 900 and top["ops_share"] == 510
    assert top["basis"]["time_per_min"] == 100 and top["basis"]["fuel_per_km"] == 200 and top["basis"]["inc_per_stop"] == 100
    s = x["summary"]
    assert s["cost"] == 5100 and s["ops"] == 510 and s["full"] == 5610 and s["cancelled"] == 1
    assert ac.group_of("return") == "ops" and ac.group_of("no_delivery") == "exc" and ac.group_of("??") == "exc"


def test_charge_split_p8a6():
    rows = [dict(ALLOC[0], charge=120), *ALLOC[1:]]
    s = ac.cost_summary(rows, "all")
    assert s["fuel"] == 300 and s["charge"] == 120
    c = ac.cards({"net_revenue": 50000, "stops": 4, "meals": 10}, 16500, s, "all")
    assert c["oil"] == 180 and c["charge"] == 120
    m = ac.rank_managers(STOPS, rows, "all", {7: "A"})[0]
    assert m["fuel"] == 300 and m["charge"] == 120
    a = {r["key"]: r for r in ac.rank_accounts(STOPS, rows, "all")}
    assert a[10]["charge"] == 120


def test_day_kind_and_special_p8a7():
    sat, sun = date(2026, 11, 7), date(2026, 11, 8)
    assert ac.day_kind(D, None, None) == "weekday" and ac.day_kind(sat, None, None) == "saturday"
    assert ac.day_kind(D, None, "대체 공휴일(추석)") == "subst" and ac.day_kind(D, None, "추석") == "closed"
    assert ac.day_kind(sun, {"is_open": True}, None) == "forced" and ac.day_kind(sun, None, None) == "closed"
    stops = [{"work_date": D, "meal": "lunch", "net_revenue": 1000}, {"work_date": D, "meal": "dinner", "net_revenue": 500},
             {"work_date": sat, "meal": "lunch", "net_revenue": 300}]
    t = ac.special_table([D, sat, sun], stops, {D: 400, sat: 100}, lambda d: ac.day_kind(d, None, None))
    assert (t["total"]["n"], t["total"]["net"], t["total"]["cost"]) == (2, 1800, 500)
    assert t["rows"][0]["kind"] == "weekday" and t["rows"][0]["cells"][0]["col"] == "both"
    c = t["rows"][1]["cells"][0]
    assert (c["col"], c["n"], c["rate"], c["contribution"]) == ("lunch", 1, 33.3, 200)


def test_account_detail_over_p8a8():
    rows = [{"work_date": D, "manager_key": 7, "stop_key": "s2", "prev_stop_key": "s1", "prev_name": "A", "meal": "lunch",
             "flags": ["long_gap"], "cluster_size": 1, "drive_ms": 600000, "dwell_ms": 360000, "extra_ms": 1800000,
             "cost_total": 100},
            {"work_date": D, "manager_key": 7, "stop_key": "s3", "prev_stop_key": None, "meal": "lunch", "flags": [],
             "cluster_size": 1, "drive_ms": 60000, "cost_total": 50}]
    gaps = [{"work_date": D, "manager_key": 7, "ref_stop_key": "s2", "extra_ms": 900000, "cost_total": 10}]
    x = ac.account_detail(rows, gaps, [], {})
    a, b = x["rows"]
    assert (a["plan_ms"], a["over_ms"], a["actual_ms"], a["no_measure"]) == (960000, 2700000, 3660000, None)
    assert b["actual_ms"] is None and b["no_measure"] == "first"
    s = x["summary"]
    assert (s["over10_n"], s["over30_n"], s["measured_n"]) == (1, 1, 1)


def test_rank_regions_p8a9():
    alloc = [dict(ALLOC[0], sido="서울", gu="강남구"), *ALLOC[1:]]
    stops = [dict(STOPS[0], sido="서울", gu="강남구"), STOPS[1]]
    reg = ac.rank_regions(stops, alloc, "all")
    by = {r["name"]: r for r in reg}
    assert by["서울 강남구"]["cost"] == 9600 and by["서울 강남구"]["net_revenue"] == 50000
    assert by["주소 미확인"]["cost"] == 4267 and sorted(r["key"] for r in reg) == [0, 1]
    ac.check_dim("region")
