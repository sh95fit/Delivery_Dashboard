"""[P8-b-2j-8] 노선 영역 = 저장 도로 경로 기반 — 순수 함수 (DB 없음, 단위 테스트 대상).

- 출발 구간(출발점이 출발지 DEP_M 안) 제외 — 모든 노선이 같은 출발지라 간선도로가 전부 겹침
- 운행일 SHARE 이상(최소 MIN_DAYS일) 지난 100m 칸만 → 폭/틈 GROW_M/SHRINK_M 닫힘 연산 (analysis_map_calc.blob과 같은 칸)
- 측정 P8-b-2j-8-0 (9~11월): 출발지 1.5km 안 평균 노선 수 5.9 → 1.6 · 3개 노선 이상 겹친 칸 7,770 → 354 · 담당 노선 배송 방문 91~100% 영역 안
- 색 = 영역이 NEAR_M 안으로 붙은 노선끼리 다른 번호 (PAL_N색)
- [P8-b-2j-9] 영역 안에 갇힌 HOLE_FILL칸(1㎢) 이하 빈 곳 채움 · 테두리 SIMPLIFY_M 단순화 (점이 적은 고리도 단순화 — mc._ring_dp는 12점 미만이면 원본으로 되돌림)
  이름표 = 담당 → 대신·임시 → 운행 적음 순으로, 먼저 놓인 이름표와 LABEL_GAP_M 이상 떨어진 자기 영역 칸
  측정 P8-b-2j-9-0: 고리 135KB → (구멍 100칸 이하 채움 · 40m) 52KB · 면적 합 192.0 → 198.0㎢ · 이름표 2km 안 짝 5
"""
from __future__ import annotations

import math
from collections import defaultdict, deque

from app.services import analysis_map_calc as mc
from app.services import analysis_route_calc as rc

DEP_M = 500
SHARE = 0.15
MIN_DAYS = 2
GROW_M, SHRINK_M = 300, 200
SIMPLIFY_M = 40       # [P8-b-2j-9] 25 → 40 (계산 칸 100m보다 작은 오차)
HOLE_FILL = 100       # [P8-b-2j-9] 갇힌 빈 곳 100칸(1㎢) 이하 = 영역에 포함
LABEL_GAP_M = 1500    # [P8-b-2j-9] 이름표 사이 최소 거리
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


def close_cells(pts) -> set:
    """[P8-b-2j-9] 칸 중심 점 → 닫힘 연산 칸 (mc.blob과 같은 칸 · 테두리는 구멍을 채운 뒤 따로 만듦)."""
    if not pts:
        return set()
    base = {(math.floor(a / mc._BDL), math.floor(b / mc._BDG)) for a, b in pts}
    g = mc._disk(GROW_M)
    big = {(i + di, j + dj) for i, j in base for di, dj in g}
    sh = mc._disk(SHRINK_M)
    return {c for c in big if all((c[0] + di, c[1] + dj) in big for di, dj in sh)} | base


def fill_holes(cells, max_n=HOLE_FILL) -> set:
    """[P8-b-2j-9] 영역에 갇힌 빈 칸 묶음 중 max_n칸 이하를 채움 (바깥과 이어진 빈 곳 · 큰 빈 곳은 그대로)."""
    if not cells or max_n <= 0:
        return set(cells)
    i0, i1 = min(i for i, _ in cells) - 1, max(i for i, _ in cells) + 1
    j0, j1 = min(j for _, j in cells) - 1, max(j for _, j in cells) + 1
    out = {(i0, j0)}
    q = deque(out)
    while q:
        x = q.popleft()
        for a, b in _N4:
            y = (x[0] + a, x[1] + b)
            if i0 <= y[0] <= i1 and j0 <= y[1] <= j1 and y not in cells and y not in out:
                out.add(y)
                q.append(y)
    filled = set(cells)
    seen: set = set()
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            c = (i, j)
            if c in cells or c in out or c in seen:
                continue
            comp, st = [c], [c]
            seen.add(c)
            while st:
                x = st.pop()
                for a, b in _N4:
                    y = (x[0] + a, x[1] + b)
                    if y not in cells and y not in out and y not in seen:
                        seen.add(y)
                        comp.append(y)
                        st.append(y)
            if len(comp) <= max_n:
                filled.update(comp)
    return filled


def _ring_s(ring, tol_m=SIMPLIFY_M):
    """[P8-b-2j-9] 닫힌 고리 단순화 — mc._ring_dp와 같은 방식이나 결과 점이 적어도 원본으로 되돌리지 않음 (4점 미만만 원본)."""
    if len(ring) < 5:
        return ring
    far = max(range(len(ring)), key=lambda m: (ring[m][0] - ring[0][0]) ** 2 + ((ring[m][1] - ring[0][1]) * _K) ** 2)
    if far in (0, len(ring) - 1):
        return ring
    out = mc._dp(ring[:far + 1], tol_m) + mc._dp(ring[far:], tol_m)[1:]
    return out if len(out) >= 4 else ring


def rings_of(cells, tol_m=SIMPLIFY_M) -> list:
    return [_ring_s(mc._chaikin(r), tol_m) for r in mc.cell_edges(cells, (mc._BDL, mc._BDG)) if len(r) >= 4]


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
        cells = fill_holes(close_cells(pts))   # [P8-b-2j-9]
        rings = rings_of(cells)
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


def _comps(cells) -> list:
    """4방향으로 이어진 칸 묶음 — 큰 순."""
    seen: set = set()
    out = []
    for c in sorted(cells):
        if c in seen:
            continue
        comp, st = [c], [c]
        seen.add(c)
        while st:
            x = st.pop()
            for a, b in _N4:
                y = (x[0] + a, x[1] + b)
                if y in cells and y not in seen:
                    seen.add(y)
                    comp.append(y)
                    st.append(y)
        out.append(comp)
    return sorted(out, key=lambda x: -len(x))


def _ll(c) -> list:
    return [round((c[0] + 0.5) * mc._BDL, 5), round((c[1] + 0.5) * mc._BDG, 5)]


def label_at(cells, placed, gap_m=LABEL_GAP_M):
    """[P8-b-2j-9] 이름표 칸 — 큰 덩어리(가장 큰 것의 20% 이상)의 안쪽 칸을 덩어리 가운데 가까운 순으로 보며
    먼저 놓인 이름표(placed)와 gap_m 이상 떨어진 첫 칸. 없으면 가장 멀리 떨어진 칸."""
    comps = _comps(cells)
    if not comps:
        return None
    big = len(comps[0])
    cands = []
    for rank, comp in enumerate(comps):
        if rank and len(comp) < big * 0.2:
            break
        st = set(comp)
        inner = [c for c in comp if all((c[0] + a, c[1] + b) in st for a, b in _N4)] or comp
        ci = sum(x[0] for x in comp) / len(comp)
        cj = sum(x[1] for x in comp) / len(comp)
        cands += [(rank, (c[0] - ci) ** 2 + (c[1] - cj) ** 2, c) for c in inner]
    cands.sort()
    best_d, best = -1.0, None
    for _, _, c in cands:
        p = _ll(c)
        d = min((_dist(p, q) for q in placed), default=math.inf)
        if d >= gap_m:
            return p
        if d > best_d:
            best_d, best = d, p
    return best


def finish(ar, support=()) -> list:
    """색 번호(붙은 노선끼리 다름 · 운행 FEW_DAYS일 이하 = 없음) · 이름표 · 겹침 [상대, km², 내 영역 중 %].
    [P8-b-2j-9] support = 대신·임시 운행 노선 키 → 색·이름표를 담당 노선 다음에 정함 (운행 적음은 맨 뒤 · 이름표 자리 차지 안 함)."""
    sup = {int(x) for x in (support or ())}

    def tier(k):
        return 2 if ar[k]["run_days"] <= mc.FEW_DAYS else 1 if int(k) in sup else 0
    keys = sorted(ar, key=lambda k: (tier(k), -len(ar[k]["cells"]), k))
    disk = mc._disk(NEAR_M)
    grown = {k: {(i + a, j + b) for i, j in _edge(ar[k]["cells"]) for a, b in disk} | ar[k]["cells"] for k in keys}
    col: dict = {}
    for k in keys:
        if ar[k]["run_days"] <= mc.FEW_DAYS:
            continue
        used = {col[k2] for k2 in col if grown[k] & ar[k2]["cells"]}
        col[k] = next((c for c in range(PAL_N) if c not in used), len(col) % PAL_N)
    placed: list = []
    labels: dict = {}
    for k in keys:
        labels[k] = label_at(ar[k]["cells"], placed)
        if labels[k] and tier(k) < 2:
            placed.append(labels[k])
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
        out.append({"key": k, "rings": ar[k]["rings"], "km2": round(len(a) * mc.BLOB_CELL_KM2, 2), "label": labels[k],
                    "color": col.get(k), "run_days": ar[k]["run_days"], "need_days": ar[k]["need"],
                    "overlap": sorted(ov, key=lambda x: -x[1])})
    return out
# END analysis_route_area_calc.py
