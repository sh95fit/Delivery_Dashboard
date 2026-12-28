"""[P8-b-2j-8] 노선 영역 = 저장 도로 경로 기반."""
import math

from app.services import analysis_map_calc as mc
from app.services import analysis_route_area_calc as ac


def _line(la0, ln0, la1, ln1, n=30):
    return [[ln0 + (ln1 - ln0) * i / n, la0 + (la1 - la0) * i / n] for i in range(n + 1)]   # 저장 형식 [경도, 위도]


def _c(la, ln):
    return (math.floor(la / mc._BDL), math.floor(ln / mc._BDG))


def test_path_cells_continuous():
    cs = ac.path_cells([[37.50, 127.00], [37.51, 127.00]])   # 점 2개 · 약 1.1km
    rows = sorted(i for i, _ in cs)
    assert rows == list(range(rows[0], rows[-1] + 1)), rows


def test_departure_and_rare_road_excluded():
    legs = []
    for d in range(1, 11):
        ds = f"2026-09-{d:02d}"
        legs.append({"manager_id": 1, "route_date": ds, "from_lat": 37.5701, "from_lng": 127.0701, "path": _line(37.57, 127.07, 37.50, 127.00)})
        legs.append({"manager_id": 1, "route_date": ds, "from_lat": 37.50, "from_lng": 127.00, "path": _line(37.50, 127.00, 37.50, 127.02)})
    legs.append({"manager_id": 1, "route_date": "2026-09-03", "from_lat": 37.50, "from_lng": 127.02, "path": _line(37.50, 127.02, 37.45, 127.02)})
    by, days, dep = ac.day_cells(legs, (37.57, 127.07))
    assert dep == 10 and len(days[1]) == 10, (dep, len(days[1]))
    cells = ac.areas(by, days)[1]["cells"]
    assert _c(37.50, 127.01) in cells
    assert _c(37.535, 127.035) not in cells, "출발 구간이 들어감"
    assert _c(37.46, 127.02) not in cells, "하루만 간 길이 들어감"


def test_colors_differ_when_near_and_label():
    legs = []
    for d in range(1, 8):
        ds = f"2026-09-{d:02d}"
        for k, la in ((1, 37.50), (2, 37.503), (3, 37.60)):
            legs.append({"manager_id": k, "route_date": ds, "from_lat": la, "from_lng": 127.0, "path": _line(la, 127.0, la, 127.02)})
    by, days, _ = ac.day_cells(legs, None)
    out = {r["key"]: r for r in ac.finish(ac.areas(by, days))}
    assert out[1]["color"] != out[2]["color"], (out[1]["color"], out[2]["color"])
    assert out[3]["color"] == 0, out[3]["color"]
    lb = out[1]["label"]
    assert lb and abs(lb[0] - 37.50) < 0.01 and 127.0 <= lb[1] <= 127.02, lb
    assert all(r[0] == r[-1] for r in out[1]["rings"])
