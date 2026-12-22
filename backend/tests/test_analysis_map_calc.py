"""[P8-b-1] 매출·비용 지도 순수 함수."""
from datetime import date

from app.services import analysis_map_calc as mc

D = date(2026, 11, 2)
PL = {1: {"name": "A", "gu": "강남구", "lat": 37.5, "lng": 127.0},
      2: {"name": "B", "gu": "서초구", "lat": 37.49, "lng": 127.01}}


def _line(aid, acc, mk, cost, dist, internal=False, flags=None):
    return {"work_date": D, "row_kind": "stop", "address_id": aid, "account_id": acc, "manager_key": mk,
            "cost_total": cost, "dist_m": dist, "entry_m": 0, "meal": "lunch", "flags": flags or [],
            "is_internal": internal}


def _build():
    lines = [_line(1, 10, 7, 1000, 500), _line(2, 20, 7, 3000, 1500), _line(1, 10, 7, 500, 0, internal=True),
             _line(None, 30, 8, 200, 0)]
    shares = [{"prep": 100}, {"prep": 300}, {"prep": 50}, {}]
    revs = [{"address_id": 1, "account_id": 10, "manager_id": 7, "meal": "lunch", "rev": 20000},
            {"address_id": 2, "account_id": 20, "manager_id": 7, "meal": "lunch", "rev": 10000},
            {"address_id": None, "account_id": 30, "manager_id": 8, "meal": "lunch", "rev": 999}]
    return mc.build_points(lines, shares, PL, revs, {10: 600, 20: 0, 99: 50})


def test_points_info_and_est():
    pts, routes, info = _build()
    by = {p["address_id"]: p for p in pts}
    assert by[1]["direct"] == 1000 and by[1]["common"] == 100 and by[1]["rev"] == 20000
    assert by[2]["direct"] + by[2]["common"] == 3300
    assert info == {"unmapped_cost": 200, "off_map_rev": 999, "est_unplaced": 50}
    assert by[1]["est"] == 600 and by[2]["est"] == 0 and routes[7]["est"] == 600


def test_finish_band_excess():
    pts, _, _ = _build()
    out, avg = mc.finish(pts, use_est=False, days=1)
    f = {p["address_id"]: p for p in out}
    assert round(avg, 4) == round(4400 / 30000, 4)
    assert f[1]["band"] == 0 and f[2]["band"] == 4
    assert f[1]["excess"] + f[2]["excess"] == 0
    out2, _ = mc.finish(pts, use_est=True, days=1)
    f2 = {p["address_id"]: p for p in out2}
    assert f2[1]["cost"] == 1700 and f2[1]["band"] == 1 and f2[2]["band"] == 3


def test_grid_and_hull():
    pts = [{"lat": 37.5001, "lng": 127.0001, "rev": 100, "cost": 10, "n": 2, "dist_m": 2000, "gu": "강남구"},
           {"lat": 37.5002, "lng": 127.0002, "rev": 100, "cost": 30, "n": 2, "dist_m": 1000, "gu": "강남구"},
           {"lat": 37.6, "lng": 127.1, "rev": 0, "cost": 5, "n": 1, "dist_m": 0, "gu": "노원구"}]
    g = mc.grid(pts, 1000, 0.2, 2)
    assert len(g) == 2
    big = max(g, key=lambda c: c["addr"])
    assert big["addr"] == 2 and big["cost"] == 40 and big["km_per"] == 0.75 and big["per_day"] == 2.0
    assert big["excess"] == 0
    h = mc.hull([(0, 0), (1, 0), (1, 1), (0, 1), (0.5, 0.5)])
    assert len(h) == 4 and [0.5, 0.5] not in h
