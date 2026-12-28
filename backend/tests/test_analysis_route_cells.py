"""[P8-b-2j-4] 노선 영역 = 500m 칸 묶음 · 바깥 테두리."""
from app.services import analysis_map_calc as mc


def test_cell_core_keeps_busy_cell():
    pts = [(37.5001, 127.0001, 30), (37.5002, 127.0002, 30), (37.5003, 127.0001, 30), (37.5001, 127.0003, 30), (37.70, 127.30, 1)]
    cells, out_n, share = mc.cell_core(pts)
    core = [c for c in cells if c[3]]
    assert len(core) == 1 and core[0][2] == 120 and core[0][4] == 4
    assert out_n == 1 and 0 < share < 10
    assert mc.cell_core([]) == ([], 0, 0.0)
    zero, n0, _ = mc.cell_core([(37.5, 127.0, 0), (37.6, 127.1, 0)])
    assert all(c[3] == 1 for c in zero) and n0 == 0


def test_cell_edges_outline():
    one = mc.cell_edges([(0, 0)])
    assert len(one) == 1 and len(one[0]) == 5 and one[0][0] == one[0][-1]
    two = mc.cell_edges([(0, 0), (0, 1)])
    assert len(two) == 1 and len(two[0]) == 5
    apart = mc.cell_edges([(0, 0), (0, 5)])
    assert len(apart) == 2
    assert mc.cell_edges([]) == []
