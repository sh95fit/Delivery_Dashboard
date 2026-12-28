"""[P8-b-2j-1] 순위 보기 저장 도로 구간 수 — road_cov(path 본문 없음) = roads(본문) 판정 일치."""
from app.services import analysis_route_calc as rc


def test_road_cov_same_as_roads():
    legs = [
        {"route_date": "2026-10-01", "seq": 1, "to_lat": 37.5, "to_lng": 127.0, "status": "ok",
         "path": [[127.0, 37.5], [127.01, 37.51], [127.02, 37.52]]},
        {"route_date": "2026-10-01", "seq": 2, "to_lat": 37.53, "to_lng": 127.03, "status": "ok", "path": None},
        {"route_date": "2026-10-02", "seq": 1, "to_lat": 37.5, "to_lng": 127.0, "status": "ok", "path": [[127.0, 37.5]]},
    ]
    old = rc.roads(legs, {"lat": 37.57, "lng": 127.06})
    lite = [{**lg, "path_type": "array" if isinstance(lg["path"], list) else None,
             "path_n": len(lg["path"]) if isinstance(lg["path"], list) else 0} for lg in legs]
    new = rc.road_cov(lite)
    assert {d: (v["n"], v["road"]) for d, v in old.items()} == {d: (v["n"], v["road"]) for d, v in new.items()}
    assert new["2026-10-01"] == {"n": 2, "road": 1, "same": 0} and new["2026-10-02"] == {"n": 1, "road": 0, "same": 0}   # [P8-b-2j-5] same 키
