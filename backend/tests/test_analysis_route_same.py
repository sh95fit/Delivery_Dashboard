"""[P8-b-2j-5] 같은 건물 연속 배송(이동 없는 구간) = 구간 수 제외 · 점선 없음."""
from app.services import analysis_route_calc as rc

P1 = [[127.0, 37.50], [127.001, 37.501], [127.002, 37.502]]


def _leg(seq, path=None, status="ok", la=37.502, ln=127.002):
    return {"route_date": "2026-09-01", "seq": seq, "path": path, "status": status, "to_lat": la, "to_lng": ln}


def test_roads_skips_same():
    legs = [_leg(1, P1), _leg(2, None, "same", 37.50201, 127.00201), _leg(3, None, "ok", 37.51, 127.01)]
    r = rc.roads(legs)["2026-09-01"]
    assert r["n"] == 2 and r["road"] == 1 and r["same"] == 1
    assert len(r["segs"]) == 2 and r["segs"][1]["road"] is False


def test_road_cov_skips_same():
    legs = [{"route_date": "2026-09-01", "status": "ok", "path_type": "array", "path_n": 5},
            {"route_date": "2026-09-01", "status": "same", "path_type": "null", "path_n": 0},
            {"route_date": "2026-09-01", "status": "ok", "path_type": "null", "path_n": 0}]
    assert rc.road_cov(legs)["2026-09-01"] == {"n": 2, "road": 1, "same": 1}
