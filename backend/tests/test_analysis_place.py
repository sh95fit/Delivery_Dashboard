from datetime import date

from app.services import analysis_place as ap

D = date(2026, 11, 2)
STREETS = {1: "서울 강남구 A로 1", 2: "서울특별시  강남구 A로 1", 3: "서울 강남구 A로 1 (5층)", 4: "서울 강남구 B로 2"}


def _r(i, acc, meals, cost):
    return {"work_date": D, "manager_key": 7, "meal": "lunch", "stop_key": f"s{i}", "account_id": acc,
            "is_internal": False, "cost_total": cost, "cancelled": False, "address_id": i, "address_name": f"이름{i}",
            "manager_name": "M", "lat": 37.5, "lng": 127.0 + i, "meals": meals, "sido": "서울", "gu": "강남구"}


def _groups(meal="all"):
    rows = ap.annotate([_r(1, 10, 10, 3000), _r(2, 10, 10, 1000), _r(3, 11, 20, 2000), _r(4, 11, 5, 4000)], STREETS)
    return ap.groups_of(rows, meal)


def test_norm_street():
    assert ap.norm_street("서울특별시  강남구 테헤란로 1 (역삼동)") == "서울 강남구 테헤란로 1"
    assert ap.place_key("", None, None, 5) == "id:5"
    assert ap.place_key(None, 37.123456, 127.0, 5) == "geo:37.1235,127.0000"


def test_groups_reduction():
    g = _groups()
    assert sorted(len(x) for x in g) == [1, 3]
    assert ap.reduction(g, lambda r: 0) == ({0: 2}, {0: 3})
    assert _groups("dinner") == []


def test_shared_address_split():
    rt = ap.ops_ratio([{"work_date": D, "manager_key": 7, "meal": "lunch", "row_kind": "stop", "cost_total": 6000}],
                      [{"return": 3000}])
    acc, places = ap.account_view(_groups(), rt)
    a, b = acc[10], acc[11]
    assert (a["visits"], a["equiv"], a["raw"], a["merged"], a["shared"], a["d_direct"], a["d_ops"]) == (1, 0.5, 2, 1, 1, -1000, -500)
    assert (b["visits"], b["equiv"], b["raw"], b["d_direct"], b["d_ops"]) == (2, 1.5, 2, 1000, 500)
    p = places[(10, "st:서울 강남구 A로 1")]
    assert p["partners"] == {10: 20, 11: 20} and len(p["members"]) == 3
    d = p["day_rows"][0]
    assert (d["n"], d["group_direct"], d["direct"], d["share"]) == (3, 6000, 3000, 50)


def test_apply_rows_account_manager_card():
    g = _groups()
    rows = [{"key": 10, "name": "A", "stops": 2, "direct": 4000, "ops": 2000, "exc": 0, "net_revenue": 20000},
            {"key": 11, "name": "B", "stops": 2, "direct": 6000, "ops": 3000, "exc": 0, "net_revenue": 30000}]
    ap.apply_rows("account", rows, g, {}, ({}, {}), lambda ks: {10: "A", 11: "B"})
    x, y = rows
    assert (x["stops"], x["raw_stops"], x["unit_n"], x["direct"], x["unit_total"]) == (1, 2, 1, 3000, 5000)
    assert x["equiv_n"] == 0.5
    assert (y["stops"], y["unit_n"], y["equiv_n"], y["unit_total"]) == (2, 2, 1.5, 5000)
    assert x["direct"] + y["direct"] == 10000 and x["adj"] + y["adj"] == 0
    p = x["places"][0]
    assert p["how"].startswith("공유 주소: A (이 고객사) 50.0%") and "B" in p["how"]
    assert [m["own"] for m in p["members"]] == [True, True, False]
    m = [{"key": 7, "stops": 4, "direct": 10000, "ops": 0, "exc": 0, "net_revenue": 50000}]
    ap.apply_rows("manager", m, g, {}, ({}, {}), lambda ks: {})
    assert (m[0]["stops"], m[0]["raw_stops"], m[0]["merged"], m[0]["unit_total"]) == (2, 4, 3, 5000)
    c = ap.card_stops({"stops": 4, "cost": 12000, "exc": 1000, "direct": 10000}, g)
    assert (c["stops"], c["stops_raw"], c["unit_total"], c["unit_normal"], c["unit_direct"]) == (2, 4, 6000, 5500, 5000)


def test_place_units_match_row_p8a10c():
    g = _groups()
    rows = [{"key": 10, "name": "A", "stops": 2, "direct": 4000, "ops": 2000, "exc": 0, "net_revenue": 20000},
            {"key": 11, "name": "B", "stops": 2, "direct": 6000, "ops": 3000, "exc": 0, "net_revenue": 30000}]
    ap.apply_rows("account", rows, g, {}, ({}, {}), lambda ks: {10: "A", 11: "B"})
    for r in rows:
        assert sum(p["direct"] for p in r["places"]) == r["direct"]
        assert sum(p["ops"] for p in r["places"]) == r["ops"]
    x = rows[0]
    p = x["places"][0]
    assert (p["unit_direct"], p["unit_full"]) == (x["unit_direct"], x["unit_total"]) == (3000, 5000)
