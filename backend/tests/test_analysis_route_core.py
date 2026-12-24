"""[P8-b-2i] 노선 핵심 영역 · 도로 경로 단순화."""
from app.services import analysis_map_calc as mc
from app.services import analysis_route_calc as rc


def test_core_hull_drops_rare_far():
    pts = [(37.50, 127.00, 30), (37.51, 127.00, 30), (37.50, 127.01, 30), (37.51, 127.01, 30), (37.70, 127.30, 1)]
    ring, center, outside = mc.core_hull(pts)
    assert outside == 1 and len(ring) == 4
    assert all(la < 37.6 for la, _ in ring)
    assert center is not None and abs(center[0] - 37.505) < 0.01
    assert mc.core_hull([]) == ([], None, 0)


def test_simplify_keeps_corner():
    path = [[37.5, 127.0 + i * 0.0001] for i in range(50)] + [[37.5 + i * 0.0001, 127.0049] for i in range(1, 50)]
    out = rc.simplify(path)
    assert out[0] == path[0] and out[-1] == path[-1]
    assert path[49] in out
    assert len(out) <= 5
    assert rc.simplify(path[:2]) == path[:2]
