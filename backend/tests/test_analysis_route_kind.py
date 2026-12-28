"""[P8-b-2j-7] 노선 성격(담당·대신/임시·운행 적음) · 겹침 범위 · 영역 테두리 단순화."""
import math

from app.services import analysis_map_calc as mc


def test_route_kind():
    assert mc.route_kind(1307, 50, 99.0) == "support"
    assert mc.route_kind(2340, 62, 5.0) == "main"
    assert mc.route_kind(5, 5, 60.0) == "few"
    assert mc.route_kind(371, 10, 92.0) == "support"
    assert mc.route_kind(100, None, None) == "main"


def test_route_rows_kind_overlap():
    by_id = {1: {"lat": 37.5, "lng": 127.0, "route": 1, "routes": [[1, 60], [2, 30]]},
             2: {"lat": 37.501, "lng": 127.001, "route": 1, "routes": [[1, 60], [2, 30]]},
             3: {"lat": 37.6, "lng": 127.2, "route": 3, "routes": [[3, 2]]}}
    routes = {1: {"rev": 1000, "cost": 100, "est": 0, "n": 120, "dist_m": 0, "addr": {1, 2}},
              2: {"rev": 500, "cost": 50, "est": 0, "n": 60, "dist_m": 0, "addr": {1, 2}},
              3: {"rev": 10, "cost": 5, "est": 0, "n": 2, "dist_m": 0, "addr": {3}}}
    days = {1: {f"2026-09-{d:02d}" for d in range(1, 21)}, 2: {f"2026-09-{d:02d}" for d in range(21, 30)}, 3: {"2026-09-01"}}
    out = {r["key"]: r for r in mc.route_rows(routes, by_id, False, 0.1, 30, run_days=days)}
    assert [out[k]["kind"] for k in (1, 2, 3)] == ["main", "support", "few"], [out[k]["kind"] for k in (1, 2, 3)]
    assert out[2]["other_share"] == 100.0 and out[1]["other_share"] == 0.0, (out[1]["other_share"], out[2]["other_share"])
    assert out[1]["overlap"] == [], out[1]["overlap"]
    o2 = {x[0]: x for x in out[2]["overlap"]}
    assert 1 in o2 and o2[1][3] == 0, out[2]["overlap"]
    assert all("kind" in r for r in mc.route_rows(routes, by_id, False, 0.1, 30))


def test_ring_dp_closed_and_smaller():
    ring = [[37.5 + 0.01 * math.sin(t * math.pi / 100), 127.0 + 0.0125 * math.cos(t * math.pi / 100)] for t in range(200)]
    ring.append(ring[0])
    out = mc._ring_dp(ring)
    assert out[0] == out[-1] and 12 <= len(out) < len(ring), len(out)
    small = ring[::20] + [ring[0]]
    assert mc._ring_dp(small) == small
