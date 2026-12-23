"""[P8-b-2b] 지도 해석 — 유형 · 왜(요인 합 = 초과 비용) · 구 · 출발지 격자."""
from collections import Counter

from app.services import analysis_map_calc as mc
from app.services import analysis_map_insight as mi

O = {"lat": 37.5, "lng": 127.0}


def _raw(aid, gu, lat, lng, rev, direct, n, km, dwell=2, vdays=10, mk=7):
    return {"address_id": aid, "name": f"P{aid}", "gu": gu, "lat": lat, "lng": lng, "rev": rev, "direct": direct,
            "common": direct // 10, "est": 0, "n": n, "dist_m": int(km * 1000 * n), "accounts": {},
            "mgrs": Counter({mk: n}), "move_ms": 0, "dwell_ms": int(dwell * 60000 * n), "extra_ms": 0,
            "vdays": {f"d{i}" for i in range(vdays)}}


def _pts():
    raw = [_raw(1, "강남구", 37.5, 127.0, 1_000_000, 50_000, 20, 1.0),
           _raw(2, "강남구", 37.501, 127.001, 800_000, 45_000, 20, 1.2),
           _raw(3, "서초구", 37.49, 127.01, 100_000, 60_000, 10, 9.0),
           _raw(4, "서초구", 37.48, 127.02, 0, 20_000, 5, 2.0),
           _raw(5, "동작구", 37.51, 126.95, 300_000, 40_000, 20, 1.1, dwell=30),
           _raw(6, "동작구", 37.512, 126.951, 200_000, 30_000, 2, 1.0, vdays=2)]
    raw += [_raw(i, "강남구", 37.5 + i * 1e-4, 127.0, 900_000, 40_000, 20, 1.0) for i in range(7, 17)]
    pts, avg = mc.finish(raw, use_est=False, days=20)
    return pts, avg


def test_types_and_why_exact():
    pts, avg = _pts()
    ins = mi.insight(pts, avg, 20, {7: "A"})
    by = {p["address_id"]: p for p in pts}
    assert [by[k]["type"] for k in (1, 2, 3, 4, 5, 6, 7)] == ["normal", "normal", "far", "zero", "dwell", "rare", "good"]
    assert "small" in by[3]["reasons"] and "small" in by[5]["reasons"]
    for p in pts:
        w = p["why"]
        assert w["cost"] + w["rev"] == p["excess"] and w["direct"] + w["common"] + w["other"] == w["cost"]
    assert by[3]["why"]["rev"] > 0 and by[1]["why"]["rev"] < 0   # 건당 매출 낮음 = 매출 요인 +
    assert sum(t["n"] for t in ins["types"]) == len(pts) and ins["check"] == 0
    assert {g["gu"] for g in ins["gu"]} == {"강남구", "서초구", "동작구"} and ins["base"]["km_q"] == 1.2


def test_grid_m_origin():
    pts, avg = _pts()
    mi.insight(pts, avg, 20)
    total = sum(p["cost"] for p in pts)
    for s in mi.GRID_SIZES:
        g = mi.grid_m(pts, s, avg, 20, O)
        assert sum(c["cost"] for c in g) == total and sum(c["addr"] for c in g) == len(pts)
    g = {c["key"]: c for c in mi.grid_m(pts, 500, avg, 20, O)}
    c0 = g["0:0"]
    assert c0["label"] == "북1·동1" and c0["dist_km"] == 0.4 and c0["bounds"][0] <= 37.5 < c0["bounds"][2]
    assert mi.cell_of(37.51, 126.95, 1000, O) == (1, -5) and mi.label(1, -5) == "북2·서5"
