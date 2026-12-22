"""[P8-b-1c] 묶음 설정 — 검증 · 대표 고객사 합산(합계 불변) · 지도 부속 배송지 방문 수 · 권한 규칙."""
import pytest

from app.services import analysis_calc as ac
from app.services import analysis_links_calc as lc
from app.services import analysis_map_calc as mc

E = {"address_id": None, "target_address_id": None, "account_id": None, "target_account_id": None, "label": None}
SAME = [{**E, "id": 1, "kind": "same", "account_id": 3270, "target_account_id": 2443, "label": "강북다인치과의원"},
        {**E, "id": 2, "kind": "same", "account_id": 3271, "target_account_id": 2443}]
ATT = [{**E, "id": 3, "kind": "attach", "address_id": 934, "target_address_id": 400}]


def test_check_rules():
    act = SAME + ATT
    for kind, body in [("same", {"account_id": 3270, "target_account_id": 9}),    # 이미 구성원
                       ("same", {"account_id": 9, "target_account_id": 3270}),    # 대표가 구성원
                       ("same", {"account_id": 2443, "target_account_id": 9}),    # 대표를 구성원으로
                       ("same", {"account_id": 5, "target_account_id": 5}),
                       ("attach", {"address_id": 400, "target_address_id": 5}),   # 부속 붙은 본 배송지
                       ("attach", {"address_id": 5, "target_address_id": 934}),   # 부속을 본으로
                       ("attach", {"address_id": 934, "target_address_id": 5}),   # 이미 부속
                       ("bad", {})]:
        with pytest.raises(ValueError):
            lc.check(kind, body, act)
    v = lc.check("keep", {"account_id": 1267, "target_account_id": 959}, act)
    assert (v["account_id"], v["target_account_id"]) == (959, 1267)
    with pytest.raises(ValueError):
        lc.check("same", {"account_id": 959, "target_account_id": 1267}, act + [{**v, "id": 4}])


def test_rank_accounts_group_total_same():
    lk = lc.Links(SAME + ATT)
    stops = [{"account_id": 2443, "net_revenue": 100, "meals": 2}, {"account_id": 3270, "net_revenue": 50, "meals": 1},
             {"account_id": 7, "net_revenue": 30, "meals": 1}]
    z = {"dist_m": 0, "entry_m": 0, "drive_ms": 0, "entry_ms": 0, "extra_ms": 0, "fuel": 0, "charge": 0}
    alloc = [{**z, "row_kind": "stop", "account_id": a, "meal": "lunch", "is_internal": False, "n": 1, "cost_total": c}
             for a, c in ((2443, 10), (3271, 5), (7, 3))]
    shares = [{"wait": 2}, {"wait": 1}, {}]
    base = ac.rank_accounts(stops, alloc, "all", shares)
    grp = ac.rank_accounts(stops, alloc, "all", shares, key=lk.acc_key)
    assert sum(r["cost"] for r in base) == sum(r["cost"] for r in grp) == 21
    assert sum(r["net_revenue"] for r in base) == sum(r["net_revenue"] for r in grp) == 180
    g = {r["key"]: r for r in grp}
    assert set(g) == {2443, 7}
    assert (g[2443]["net_revenue"], g[2443]["direct"], g[2443]["ops"]) == (150, 15, 3)
    assert lk.decorate(grp, {2443: "강북다인치과의원(7층)", 3270: "2층", 3271: "5층"}) == 1
    assert g[2443]["name"] == "강북다인치과의원"
    assert [m["key"] for m in g[2443]["group"]["members"]] == [2443, 3270, 3271]
    assert lk.sum_by_rep({2443: 10, 3270: 5, 7: 1}) == {2443: 15, 7: 1}


def test_map_attach_one_visit():
    lk = lc.Links(ATT)
    places = {400: {"name": "기린", "gu": "서초구", "lat": 37.5026, "lng": 127.025},
              934: {"name": "세트", "gu": "서초구", "lat": 37.5026, "lng": 127.0248}}
    b = {"row_kind": "stop", "is_internal": False, "meal": "lunch", "manager_key": 15, "account_id": 359,
         "flags": [], "entry_m": 0}
    lines = [{**b, "work_date": "2026-11-02", "address_id": 400, "cost_total": 1000, "dist_m": 100},
             {**b, "work_date": "2026-11-02", "address_id": 934, "cost_total": 900, "dist_m": 14000},
             {**b, "work_date": "2026-11-03", "address_id": 934, "cost_total": 500, "dist_m": 200}]
    rev = [{"address_id": 400, "account_id": 359, "manager_id": 15, "meal": "lunch", "rev": 50000},
           {"address_id": 934, "account_id": 359, "manager_id": 15, "meal": "lunch", "rev": 100}]
    pts, _, info = mc.build_points(lk.remap_lines(lines, places), [{}, {}, {}], places, lk.remap_rev(rev, places))
    assert [p["address_id"] for p in pts] == [400]
    assert (pts[0]["direct"], pts[0]["rev"], pts[0]["n"]) == (2400, 50100, 2)   # 11-02 본+부속 = 1방문 · 11-03 부속만
    assert info["unmapped_cost"] == 0


def test_permission_rule():
    from app.permissions import resolve
    assert resolve("/analysis/links", "POST") == ("analysis", "U")
    assert resolve("/api/analysis/links/3", "DELETE") == ("analysis", "U")
    assert resolve("/analysis/links", "GET") == ("analysis", "R")
