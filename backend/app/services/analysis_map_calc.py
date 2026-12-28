"""[P8-b-1] 매출·비용 지도 — 순수 함수 (DB 없음, 단위 테스트 대상).

- 점 = 배송지(address_id). 물류비 = 배송 직접비 + 운영 공통비 몫 (고객사 순위와 같은 기준 · 예외 비용·직원식 제외)
- 색 = 물류비율 ÷ 기간 평균 (배수 구간 BANDS) · 정렬 = 초과 비용 = 물류비 − 순매출 × 평균 비율
- 측정 2026-12-22 (9~11월): 평균 8.09% · 초과 비용 상위 10 = 하루 0.4~1.0건 · 건당 4.4~14.4km (중앙 1.04km)
"""
from __future__ import annotations

import math
from collections import Counter

from app.services.cost_alloc_calc import split_int

NO_KEY = -1
BANDS = (0.5, 0.8, 1.25, 2.0)   # 대칭 배수 (½ ↔ 2배, 0.8 ↔ 1.25배)
BAND_LABEL = ("평균의 ½ 이하", "½~0.8배", "평균 수준 (0.8~1.25배)", "1.25~2배", "2배 초과")
GRIDS = {500: (0.0045, 0.0057), 1000: (0.009, 0.0114)}   # 위도 37.5° 근사 (도 단위)


def _i(v) -> int:
    return int(v or 0)


def _k(v) -> int:
    return NO_KEY if v is None else int(v)


def band(mul):
    if mul is None:
        return None
    for i, t in enumerate(BANDS):
        if mul <= t:
            return i
    return len(BANDS)


def _split(total: int, weights: list) -> list:
    if not total or not weights:
        return [0] * len(weights)
    w = [max(int(x), 0) for x in weights]
    if not sum(w):
        w = [1] * len(w)
    return split_int(int(total), w)


def build_points(lines, shares, places, rev_rows, est_acc=None, meal="all"):
    """lines·shares = 분석 계산 후 배분 줄과 공통비 몫(같은 순서), places = {address_id: {name, gu, lat, lng}},
    rev_rows = [{address_id, account_id, manager_id, meal, rev}], est_acc = {고객사: 추정·예상 금액}
    반환 (배송지 목록, 노선 {key: 합계}, info{unmapped_cost, off_map_rev, est_unplaced})"""
    pts: dict = {}
    routes: dict = {}
    acc_w: dict = {}
    info = {"unmapped_cost": 0, "off_map_rev": 0, "est_unplaced": 0}

    def box(aid):
        p = places.get(aid) or {}
        return pts.setdefault(aid, {"address_id": aid, "name": p.get("name"), "gu": p.get("gu"),
                                    "lat": p.get("lat"), "lng": p.get("lng"), "rev": 0, "direct": 0, "common": 0,
                                    "est": 0, "n": 0, "dist_m": 0, "accounts": {}, "mgrs": Counter(),
                                    "move_ms": 0, "dwell_ms": 0, "extra_ms": 0, "vdays": set()})   # [P8-b-2b]

    def acc(x, k):
        return x["accounts"].setdefault(k, {"rev": 0, "cost": 0, "n": 0})

    def route(mk):
        return routes.setdefault(mk, {"rev": 0, "cost": 0, "est": 0, "n": 0, "dist_m": 0, "addr": set()})

    main_v: set = set()   # [P8-b-1c] 부속 배송지 = 같은 날·노선·식사 본 배송지 방문이 있으면 방문 수에 안 셈
    for r in lines:
        if r.get("row_kind") == "stop" and not r.get("attached") and r.get("address_id") is not None:
            main_v.add((int(r["address_id"]), str(r.get("work_date")), _k(r.get("manager_key")), r.get("meal")))
    seen_v: set = set()

    def visit(r, aid, mk) -> bool:
        if not r.get("attached"):
            return True
        k = (aid, str(r.get("work_date")), mk, r.get("meal"))
        if k in main_v or k in seen_v:
            return False
        seen_v.add(k)
        return True

    for r, sh in zip(lines, shares):
        if r.get("row_kind") != "stop" or r.get("is_internal"):
            continue
        if meal != "all" and r.get("meal") != meal:
            continue
        c, com = _i(r.get("cost_total")), sum(sh.values())
        aid = None if r.get("address_id") is None else int(r["address_id"])
        if aid is None or aid not in places:
            info["unmapped_cost"] += c + com
            continue
        d = _i(r.get("dist_m")) + _i(r.get("entry_m"))
        mk, ak = _k(r.get("manager_key")), _k(r.get("account_id"))
        x = box(aid)
        x["direct"] += c
        x["common"] += com
        x["dist_m"] += d
        x["move_ms"] += _i(r.get("drive_ms")) + _i(r.get("entry_ms"))   # [P8-b-2b] 왜 분해용 시간
        x["dwell_ms"] += _i(r.get("dwell_ms"))
        x["extra_ms"] += _i(r.get("extra_ms"))
        acc(x, ak)["cost"] += c + com
        rt = route(mk)
        rt["cost"] += c + com
        rt["dist_m"] += d
        rt["addr"].add(aid)
        if "cancelled" not in (r.get("flags") or []) and visit(r, aid, mk):
            x["n"] += 1
            x["vdays"].add(str(r.get("work_date")))   # [P8-b-2b] 방문일
            acc(x, ak)["n"] += 1
            rt["n"] += 1
            x["mgrs"][mk] += 1
        w = acc_w.setdefault(ak, {})
        w[(aid, mk)] = w.get((aid, mk), 0) + d
    for rr in rev_rows:
        if meal != "all" and rr.get("meal") != meal:
            continue
        v = _i(rr.get("rev"))
        aid = None if rr.get("address_id") is None else int(rr["address_id"])
        if aid is None or aid not in places:
            info["off_map_rev"] += v
            continue
        x = box(aid)
        x["rev"] += v
        acc(x, _k(rr.get("account_id")))["rev"] += v
        route(_k(rr.get("manager_id")))["rev"] += v
    for ak, amt in (est_acc or {}).items():
        amt = _i(amt)
        if not amt:
            continue
        w = acc_w.get(_k(ak))
        if not w:
            info["est_unplaced"] += amt
            continue
        ks = list(w)
        for (aid, mk), v in zip(ks, _split(amt, [w[k] for k in ks])):
            pts[aid]["est"] += v
            routes[mk]["est"] += v
    return list(pts.values()), routes, info


def finish(points, use_est: bool, days: int):
    """배수·구간·초과 비용·하루 건·건당 km. 반환 (점 목록, 평균 비율)."""
    def cost(p):
        return p["direct"] + p["common"] + (p["est"] if use_est else 0)
    R = sum(p["rev"] for p in points)
    C = sum(cost(p) for p in points)
    avg = C / R if R > 0 else None
    out = []
    for p in points:
        c, rv = cost(p), p["rev"]
        mul = round(c / rv / avg, 2) if rv > 0 and avg else None
        top = p["mgrs"].most_common()
        out.append({"address_id": p["address_id"], "name": p["name"], "gu": p["gu"], "lat": p["lat"], "lng": p["lng"],
                    "rev": rv, "direct": p["direct"], "common": p["common"], "est": p["est"], "cost": c,
                    "ratio": round(c * 100 / rv, 1) if rv > 0 else None, "mul": mul,
                    "band": band(mul) if rv > 0 else None,
                    "excess": int(round(c - rv * avg)) if avg else c,
                    "n": p["n"], "per_day": round(p["n"] / days, 2) if days else None,
                    "dist_m": p["dist_m"], "km_per": round(p["dist_m"] / p["n"] / 1000, 2) if p["n"] else None,
                    "route": top[0][0] if top else None, "routes": [[k, v] for k, v in top],
                    "accounts": p["accounts"],
                    "move_ms": p.get("move_ms", 0), "dwell_ms": p.get("dwell_ms", 0), "extra_ms": p.get("extra_ms", 0),
                    "visit_days": len(p.get("vdays") or ())})   # [P8-b-2b]
    return out, avg


def grid(points, size: int, avg, days: int) -> list:
    """finish 결과 점 → 격자 칸 합계 (bounds = [남, 서, 북, 동])."""
    dlat, dlng = GRIDS[size]
    g: dict = {}
    for p in points:
        if p.get("lat") is None or p.get("lng") is None:
            continue
        i, j = int(p["lat"] // dlat), int(p["lng"] // dlng)
        c = g.setdefault((i, j), {"rev": 0, "cost": 0, "n": 0, "dist_m": 0, "addr": 0, "gu": Counter()})
        for f in ("rev", "cost", "n", "dist_m"):
            c[f] += p[f]
        c["addr"] += 1
        if p.get("gu"):
            c["gu"][p["gu"]] += 1
    out = []
    for (i, j), c in g.items():
        mul = round(c["cost"] / c["rev"] / avg, 2) if c["rev"] > 0 and avg else None
        out.append({"key": f"{i}:{j}", "bounds": [i * dlat, j * dlng, (i + 1) * dlat, (j + 1) * dlng],
                    "gu": c["gu"].most_common(1)[0][0] if c["gu"] else None, "addr": c["addr"],
                    "rev": c["rev"], "cost": c["cost"], "n": c["n"], "mul": mul,
                    "band": band(mul) if c["rev"] > 0 else None,
                    "excess": int(round(c["cost"] - c["rev"] * avg)) if avg else c["cost"],
                    "per_day": round(c["n"] / days, 2) if days else None,
                    "km_per": round(c["dist_m"] / c["n"] / 1000, 2) if c["n"] else None})
    return out


def hull(coords: list) -> list:
    """볼록 껍질 (monotone chain). coords = [(lat, lng)] → [[lat, lng], ...]"""
    s = sorted(set(coords))
    if len(s) <= 2:
        return [list(p) for p in s]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in s:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(s):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return [list(p) for p in lo[:-1] + up[:-1]]


CORE_SHARE = 0.9   # [P8-b-2i] 노선 핵심 영역 = 방문 90%


def core_hull(pts_w, share=CORE_SHARE):
    """[P8-b-2i] 노선 핵심 영역 — pts_w = [(위도, 경도, 방문 수)].
    방문 가중 중심에서 가까운 배송지부터 방문 누적이 share 이상 될 때까지 담은 볼록 껍질.
    반환 (껍질, 중심 [위도, 경도], 영역 밖 배송지 수). 드물게 가는 먼 곳 하나가 영역을 키우지 않게 함."""
    pts_w = [(float(a), float(b), max(int(w or 0), 0)) for a, b, w in pts_w]
    if not pts_w:
        return [], None, 0
    tot = sum(w for _, _, w in pts_w)
    if tot <= 0:
        return hull([(a, b) for a, b, _ in pts_w]), None, 0
    clat = sum(a * w for a, _, w in pts_w) / tot
    clng = sum(b * w for _, b, w in pts_w) / tot
    k = math.cos(math.radians(clat))
    srt = sorted(pts_w, key=lambda p: (p[0] - clat) ** 2 + ((p[1] - clng) * k) ** 2)
    keep, cum = [], 0
    for a, b, w in srt:
        keep.append((a, b))
        cum += w
        if cum >= tot * share:
            break
    return hull(keep), [round(clat, 5), round(clng, 5)], len(pts_w) - len(keep)


CELL_DEG = GRIDS[500]   # [P8-b-2j-4] 노선 영역 칸 = 격자 탭 500m와 같은 크기 (칸 위치 = 위도·경도 0 기준)
CELL_SHARE = 0.9


def cell_core(pts_w, share=CELL_SHARE):
    """[P8-b-2j-4] 노선 영역 = 500m 칸 묶음. 방문 많은 칸부터 방문 share까지 = 핵심(1).
    볼록 껍질과 달리 안 다니는 빈 땅을 칠하지 않고, 떨어진 동네는 따로 남음 (측정 P8-b-2j-4-0).
    반환 = (cells [[i, j, 방문, 핵심 1/0, 배송지 수]] 방문 많은 순, 핵심 밖 배송지 수, 핵심 밖 방문 비중 %)."""
    dl, dg = CELL_DEG
    acc: dict = {}
    for la, ln, w in pts_w:
        k = (math.floor(float(la) / dl), math.floor(float(ln) / dg))
        x = acc.setdefault(k, [0, 0])
        x[0] += max(int(w or 0), 0)
        x[1] += 1
    if not acc:
        return [], 0, 0.0
    tot = sum(v[0] for v in acc.values())
    out, cum, out_n, full = [], 0, 0, False
    for (i, j), (v, n) in sorted(acc.items(), key=lambda kv: (-kv[1][0], kv[0])):
        core = 1 if (tot <= 0 or not full) else 0
        if core:
            cum += v
            if tot > 0 and cum >= tot * share:
                full = True
        else:
            out_n += n
        out.append([i, j, v, core, n])
    return out, out_n, (round((tot - cum) * 100 / tot, 1) if tot > 0 else 0.0)


def cell_edges(cells) -> list:
    """[P8-b-2j-4] 칸 묶음 바깥 테두리 — 이웃 칸과 맞닿은 변은 빼고 이어 붙인 선 [[[위도, 경도], ...], ...] (같은 줄 위 중간 꼭짓점 생략)."""
    st = {(int(i), int(j)) for i, j in cells}
    segs = []
    for i, j in st:
        if (i - 1, j) not in st:
            segs.append(((i, j), (i, j + 1)))
        if (i + 1, j) not in st:
            segs.append(((i + 1, j), (i + 1, j + 1)))
        if (i, j - 1) not in st:
            segs.append(((i, j), (i + 1, j)))
        if (i, j + 1) not in st:
            segs.append(((i, j + 1), (i + 1, j + 1)))
    adj: dict = {}
    for n, (a, b) in enumerate(segs):
        adj.setdefault(a, []).append(n)
        adj.setdefault(b, []).append(n)
    used = [False] * len(segs)
    dl, dg = CELL_DEG
    out = []
    for n0 in sorted(range(len(segs)), key=lambda n: segs[n]):
        if used[n0]:
            continue
        used[n0] = True
        line = list(segs[n0])
        while True:
            cur = line[-1]
            nx = next((m for m in adj[cur] if not used[m]), None)
            if nx is None:
                break
            used[nx] = True
            p, q = segs[nx]
            line.append(q if p == cur else p)
        pts = [line[0]]
        for k in range(1, len(line) - 1):
            p0, p1, p2 = pts[-1], line[k], line[k + 1]
            if p0[0] == p1[0] == p2[0] or p0[1] == p1[1] == p2[1]:
                continue
            pts.append(p1)
        pts.append(line[-1])
        out.append([[round(i * dl, 6), round(j * dg, 6)] for i, j in pts])
    return out


def route_rows(routes: dict, by_id: dict, use_est: bool, avg, days: int) -> list:
    out = []
    for mk, r in routes.items():
        c, rv = r["cost"] + (r["est"] if use_est else 0), r["rev"]
        mul = round(c / rv / avg, 2) if rv > 0 and avg else None
        coords = [(by_id[a]["lat"], by_id[a]["lng"]) for a in r["addr"]
                  if a in by_id and by_id[a].get("lat") is not None]
        wts = [(by_id[a]["lat"], by_id[a]["lng"], dict((int(k), v) for k, v in by_id[a].get("routes") or []).get(int(mk), 0))
               for a in r["addr"] if a in by_id and by_id[a].get("lat") is not None]   # [P8-b-2i] 노선별 방문 수
        core, center, outside = core_hull(wts)
        cells, c_out, c_share = cell_core(wts)   # [P8-b-2j-4] 칸 묶음 영역
        out.append({"key": mk, "rev": rv, "cost": c, "est": r["est"], "n": r["n"], "addr": len(r["addr"]),
                    "per_day": round(r["n"] / days, 2) if days else None,
                    "km_per": round(r["dist_m"] / r["n"] / 1000, 2) if r["n"] else None,
                    "mul": mul, "band": band(mul) if rv > 0 else None,
                    "excess": int(round(c - rv * avg)) if avg else c, "hull": hull(coords),
                    "core": core, "center": center, "outside": outside,
                    "cells": cells, "edges": cell_edges([(c[0], c[1]) for c in cells if c[3]]),
                    "cell_outside": c_out, "cell_out_share": c_share, "cell_deg": list(CELL_DEG)})
    return sorted(out, key=lambda v: -v["rev"])
# END analysis_map_calc.py
