"""[P8-b-2j-8] 노선 영역 = 저장 도로 경로 기반 — 순수 함수 (DB 없음, 단위 테스트 대상).

- 출발 구간(출발점이 출발지 DEP_M 안) 제외 — 모든 노선이 같은 출발지라 간선도로가 전부 겹침
- 운행일 SHARE 이상(최소 MIN_DAYS일) 지난 100m 칸만 → 폭/틈 GROW_M/SHRINK_M 닫힘 연산 (analysis_map_calc.blob)
- 측정 P8-b-2j-8-0 (9~11월): 출발지 1.5km 안 평균 노선 수 5.9 → 1.6 · 3개 노선 이상 겹친 칸 7,770 → 354 · 담당 노선 배송 방문 91~100% 영역 안
- 색 = 영역이 NEAR_M 안으로 붙은 노선끼리 다른 번호 (PAL_N색) · 이름표 = 가장 큰 덩어리 가운데 칸
"""
from __future__ import annotations

import math
from collections import defaultdict

from app.services import analysis_map_calc as mc
from app.services import analysis_route_calc as rc

DEP_M = 500
SHARE = 0.15
MIN_DAYS = 2
GROW_M, SHRINK_M = 300, 200
SIMPLIFY_M = 25
NEAR_M = 500
PAL_N = 12
_K = math.cos(math.radians(mc.BLOB_LAT0))
_N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _dist(a, b) -> float:
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * _K)


def path_cells(path) -> set:
    """[[위도, 경도]] 경로가 지나는 100m 칸 — 이웃 칸을 넘어갈 때만 보간 (빈틈 없음)."""
    dl, dg = mc._BDL, mc._BDG
    out: set = set()
    prev = None
    for la, ln in path:
        c = (math.floor(la / dl), math.floor(ln / dg))
        if prev is not None:
            (pi, pj), (pla, pln) = prev
            gap = max(abs(c[0] - pi), abs(c[1] - pj))
            if gap > 1:
                for s in range(1, gap):
                    t = s / gap
                    out.add((math.floor((pla + (la - pla) * t) / dl), math.floor((pln + (ln - pln) * t) / dg)))
        out.add(c)
        prev = (c, (la, ln))
    return out


def day_cells(legs, origin):
    """legs = [{manager_id, route_date, from_lat, from_lng, path}] → ({(노선, 날짜): 칸}, {노선: 운행일}, 출발 구간 수)."""
    by: dict = defaultdict(set)
    days: dict = defaultdict(set)
    dep = 0
    o = (float(origin[0]), float(origin[1])) if origin else None
    for lg in legs:
        if lg.get("manager_id") is None:
            continue
        p = rc.road_path(lg.get("path"))
        if len(p) < 2:
            continue
        k, d = int(lg["manager_id"]), str(lg["route_date"])[:10]
        days[k].add(d)
        if o and lg.get("from_lat") is not None and lg.get("from_lng") is not None \
                and _dist((float(lg["from_lat"]), float(lg["from_lng"])), o) < DEP_M:
            dep += 1
            continue
        by[(k, d)] |= path_cells(p)
    return by, days, dep


def areas(by, days) -> dict:
    cnt: dict = defaultdict(lambda: defaultdict(int))
    for (k, _), cs in by.items():
        for x in cs:
            cnt[k][x] += 1
    out = {}
    for k, cm in cnt.items():
        rd = len(days.get(k, ()))
        need = max(MIN_DAYS, math.ceil(rd * SHARE))
        pts = [((i + 0.5) * mc._BDL, (j + 0.5) * mc._BDG) for (i, j), n in cm.items() if n >= need]
        rings, cells = mc.blob(pts, GROW_M, SHRINK_M, SIMPLIFY_M)
        if rings:
            out[k] = {"rings": rings, "cells": cells, "run_days": rd, "need": need}
    return out


def _edge(cells) -> list:
    return [c for c in cells if any((c[0] + a, c[1] + b) not in cells for a, b in _N4)]


def _label(cells):
    seen: set = set()
    best: list = []
    for c in sorted(cells):
        if c in seen:
            continue
        comp, st = [], [c]
        seen.add(c)
        while st:
            x = st.pop()
            comp.append(x)
            for a, b in _N4:
                y = (x[0] + a, x[1] + b)
                if y in cells and y not in seen:
                    seen.add(y)
                    st.append(y)
        if len(comp) > len(best):
            best = comp
    if not best:
        return None
    ci = sum(x[0] for x in best) / len(best)
    cj = sum(x[1] for x in best) / len(best)
    i, j = min(best, key=lambda x: ((x[0] - ci) ** 2 + (x[1] - cj) ** 2, x))
    return [round((i + 0.5) * mc._BDL, 5), round((j + 0.5) * mc._BDG, 5)]


def finish(ar) -> list:
    """색 번호(붙은 노선끼리 다름 · 운행 FEW_DAYS일 이하 = 없음) · 이름표 · 겹침 [상대, km², 내 영역 중 %]."""
    keys = sorted(ar, key=lambda k: (-len(ar[k]["cells"]), k))
    disk = mc._disk(NEAR_M)
    grown = {k: {(i + a, j + b) for i, j in _edge(ar[k]["cells"]) for a, b in disk} | ar[k]["cells"] for k in keys}
    col: dict = {}
    for k in keys:
        if ar[k]["run_days"] <= mc.FEW_DAYS:
            continue
        used = {col[k2] for k2 in col if grown[k] & ar[k2]["cells"]}
        col[k] = next((c for c in range(PAL_N) if c not in used), len(col) % PAL_N)
    out = []
    for k in keys:
        a = ar[k]["cells"]
        ov = []
        for k2 in keys:
            if k2 == k:
                continue
            n = len(a & ar[k2]["cells"])
            if n * mc.BLOB_CELL_KM2 >= 0.1:
                ov.append([k2, round(n * mc.BLOB_CELL_KM2, 2), round(n * 100 / len(a), 1)])
        out.append({"key": k, "rings": ar[k]["rings"], "km2": round(len(a) * mc.BLOB_CELL_KM2, 2), "label": _label(a),
                    "color": col.get(k), "run_days": ar[k]["run_days"], "need_days": ar[k]["need"],
                    "overlap": sorted(ov, key=lambda x: -x[1])})
    return out
# END analysis_route_area_calc.py
