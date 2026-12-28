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


# [P8-b-2j-9] 구멍 채움 · 작은 고리 단순화 · 이름표 간격 · 대신 노선 순서
def test_close_cells_same_as_blob():
    pts = [(37.50, 127.00), (37.505, 127.004), (37.52, 127.03)]
    assert ac.close_cells(pts) == mc.blob(pts, ac.GROW_M, ac.SHRINK_M)[1]


def _frame(i0, j0, n, t):
    return {(i, j) for i in range(i0, i0 + n) for j in range(j0, j0 + n) if min(i - i0, j - j0, i0 + n - 1 - i, j0 + n - 1 - j) < t}


def test_fill_small_hole_only():
    small, big = _frame(0, 0, 7, 2), _frame(100, 100, 22, 3)   # 안쪽 빈 곳 9칸 · 256칸
    f = ac.fill_holes(small | big, 100)
    assert (small | big) <= f
    assert (3, 3) in f, "작은 구멍이 안 채워짐"
    assert (110, 110) not in f, "큰 빈 곳이 채워짐"


def test_ring_simplify_small_ring():
    ring = [[37.5 + 0.0015 * math.sin(2 * math.pi * t / 40), 127.0 + 0.0019 * math.cos(2 * math.pi * t / 40)] for t in range(40)]
    ring.append(ring[0])
    s = ac._ring_s(ring, 40)
    assert 4 <= len(s) < len(ring), len(s)
    assert s[0] == s[-1]


def test_labels_spread_and_support_after_main():
    blk = {(i, j) for i in range(40) for j in range(40)}   # 4km × 4km 같은 영역 3개
    ar = {k: {"rings": [], "cells": set(blk), "run_days": 30, "need": 5} for k in (1, 2, 3)}
    out = {r["key"]: r for r in ac.finish(ar, support=(1,))}
    lbs = [out[k]["label"] for k in (1, 2, 3)]
    assert all(lbs), lbs
    for i in range(3):
        for j in range(i + 1, 3):
            assert ac._dist(lbs[i], lbs[j]) >= ac.LABEL_GAP_M - 1, (i, j, lbs)
    assert [out[k]["color"] for k in (2, 3, 1)] == [0, 1, 2], [out[k]["color"] for k in (1, 2, 3)]
