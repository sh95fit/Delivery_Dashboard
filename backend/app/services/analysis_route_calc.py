"""[P8-b-2d · P8-b-2e · P8-b-2f] 노선 일자별 비용 순위 · 비싼 이유 — 순수 함수 (DB 없음, 단위 테스트 대상).

[P8-b-2e] 2026-12-23 진단 (9~11월): 일 비용 대부분이 인건비이고 월 일할 차이(최환영 9월 136,232 / 기간 중앙 125,334)가
일 비용 순위를 좌우 → 비교는 '같은 달' 안에서, 기본 지표 = 건당 비용. 배송 없는 근무일·비용 0원 배송일은 순위에서 분리.
- 일 비용 = fact_cost_day cost_total (물류비 화면과 같음). 구성 = 인건비·실적(인센티브)·부가·차량유류·기타(나머지 → 합 일치)
- 지표 = 건당 비용(per_stop) · 일 비용(cost) · 물류비율(ratio). 순위 = 비교 가능한 날만, 색 = 순위 5등분
- 높음 = 같은 달 상위 20% 경계(p80) 초과 그리고 같은 달 중앙값 × MIN_GAP 초과 (편차 작은 노선은 높음 없음)
- 이유 = 높음인 날만 (같은 달 중앙값 대비)
- 드문 배송지 = 기간 중 이 노선 방문일 ≤ max(2, 배송일 × 5%) (배송일 5일 이상일 때만)
"""
from __future__ import annotations

import json
import math
from datetime import date
from statistics import median

WD = "월화수목금토일"
METRICS = ("per_stop", "cost", "ratio")
METRIC_LABEL = {"per_stop": "건당 비용", "cost": "일 비용", "ratio": "물류비율"}
HI = 1.15
Q_HI = 0.8
MIN_GAP = 1.05
FLAT = 1.1
RARE_SHARE = 0.05
RARE_MIN = 2
RARE_MIN_DAYS = 5
FEW_SHARE = 0.25   # [P8-b-2f] 소량 배송일 = 같은 달 배송 곳 중앙값의 25% 이하 (최소 FEW_MIN곳)
FEW_MIN = 2
ROAD_MAX = 100   # [P8-b-2f] 순위 보기 하루 도로 경로 점 상한 · [P8-b-2g-3] 200→120 · [P8-b-2h] 120→100 (최대 306KB → 300KB 이하)
PER_KEYS = ("per_stop", "ratio", "km_per")   # 소량 배송일 제외하고 중앙값 계산
PARTS = (("labor", ("labor", "labor_est", "ot_expected"), "인건비"),
         ("incentive", ("incentive",), "실적(인센티브)"),
         ("extras", ("extras",), "부가 비용"),
         ("car", ("vehicle", "fuel", "fuel_est"), "차량·유류"))
PART_KEYS = tuple(k for k, _, _ in PARTS) + ("other",)
PART_LABEL = {**{k: lab for k, _, lab in PARTS}, "other": "기타 (부가세 등 나머지)"}
BASE_KEYS = ("cost", "stops", "km", "km_per", "per_stop", "ratio", "rev", "extras")


def _int(v):
    return int(v or 0)


def _med(xs):
    xs = [x for x in xs if x is not None]
    return median(xs) if xs else None


def _q(xs, f):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[min(len(xs) - 1, max(0, math.ceil(len(xs) * f) - 1))]


def _ids(v):
    if v is None:
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return [v]
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    return [str(v)]


def _val(d, m):
    if d["skip"] or (d.get("few") and m != "cost"):   # [P8-b-2f] 소량 배송일은 일 비용 순위에만
        return None
    return d[m]


def _new(d):
    return {"date": d, "cost": 0, "parts": dict.fromkeys(PART_KEYS, 0), "rev": 0, "dist_m": 0,
            "keys": set(), "addr": {}, "addr_m": {}, "line": []}


def _base(ds):
    work = [d for d in ds if not d["skip"]]
    full = [d for d in work if not d.get("few")]
    b = {k: _med([d[k] for d in (full if k in PER_KEYS else work)]) for k in BASE_KEYS}
    b["parts"] = {k: _med([d["parts"][k] for d in work]) for k in PART_KEYS}
    b["p80"] = {m: _q([_val(d, m) for d in work], Q_HI) for m in METRICS}
    b["n"], b["n_work"], b["n_few"] = len(ds), len(work), len(work) - len(full)
    return b


def build(cost_rows, stop_rows, leg_rows) -> dict:
    by: dict = {}
    for r in cost_rows:
        x = by.setdefault(str(r["work_date"]), _new(str(r["work_date"])))
        tot = _int(r.get("cost_total"))
        x["cost"] += tot
        known = 0
        for k, cols, _ in PARTS:
            v = sum(_int(r.get(c)) for c in cols)
            x["parts"][k] += v
            known += v
        x["parts"]["other"] += tot - known
    skey: dict = {}
    for s in stop_rows:
        if s.get("cancelled"):
            continue
        d = str(s["work_date"])
        x = by.setdefault(d, _new(d))
        k = str(s["stop_key"])
        x["keys"].add(k)
        x["rev"] += _int(s.get("net_revenue"))
        if s.get("address_id") is not None:
            a = int(s["address_id"])
            x["addr"][a] = s.get("address_name")
            skey[(d, k)] = a
    for lg in leg_rows:
        d = str(lg["route_date"])
        x = by.setdefault(d, _new(d))
        m = _int(lg.get("distance_m"))
        x["dist_m"] += m
        if lg.get("to_lat") is not None and lg.get("status") != "unreachable":
            x["line"].append([round(float(lg["to_lat"]), 5), round(float(lg["to_lng"]), 5)])
        for a in {skey.get((d, k)) for k in _ids(lg.get("to_stop_ids"))} - {None}:
            x["addr_m"][a] = x["addr_m"].get(a, 0) + m
    live = [x for x in by.values() if x["cost"] or x["keys"]]
    freq: dict = {}
    for x in live:
        for a in x["addr"]:
            freq[a] = freq.get(a, 0) + 1
    nd = sum(1 for x in live if x["keys"])
    rare_max = max(RARE_MIN, math.ceil(nd * RARE_SHARE)) if nd >= RARE_MIN_DAYS else 0
    days = []
    for x in live:
        n = len(x["keys"])
        km = round(x["dist_m"] / 1000, 1) if x["dist_m"] else None
        rare = [{"address_id": a, "name": nm, "visits": freq[a],
                 "km": round(x["addr_m"][a] / 1000, 1) if x["addr_m"].get(a) else None}
                for a, nm in x["addr"].items() if rare_max and freq[a] <= rare_max]
        days.append({"date": x["date"], "wd": date.fromisoformat(x["date"]).weekday(), "month": x["date"][:7],
                     "cost": x["cost"], "parts": x["parts"], "extras": x["parts"]["extras"], "stops": n, "addr": len(x["addr"]),
                     "rev": x["rev"], "ratio": round(x["cost"] * 100 / x["rev"], 1) if x["rev"] > 0 and n else None,
                     "km": km, "km_per": round(km / n, 2) if km and n else None,
                     "per_stop": round(x["cost"] / n) if n else None, "no_delivery": n == 0,
                     "skip": "no_delivery" if n == 0 else ("no_cost" if x["cost"] <= 0 else None),
                     "rare": rare, "line": x["line"]})
    days.sort(key=lambda d: d["date"])
    mstops: dict = {}
    for d in days:
        if d["stops"]:
            mstops.setdefault(d["month"], []).append(d["stops"])
    for d in days:
        md = _med(mstops.get(d["month"], []))
        lim = max(FEW_MIN, math.ceil(md * FEW_SHARE)) if md else FEW_MIN
        d["few"], d["few_limit"] = bool(not d["skip"] and d["stops"] <= lim), lim
    months: dict = {}
    for d in days:
        months.setdefault(d["month"], []).append(d)
    mbase = {m: _base(ds) for m, ds in months.items()}
    spread, flat = {}, {}
    for m in METRICS:
        vals = [_val(d, m) for d in days]
        ranked = sorted((d for d in days if _val(d, m) is not None), key=lambda d: -_val(d, m))
        for d in days:
            d.setdefault("by", {})[m] = {"rank": None, "band": None, "value": _val(d, m), "high": False, "reasons": []}
        for i, d in enumerate(ranked):
            mb = mbase[d["month"]]
            v, p80, md = _val(d, m), mb["p80"][m], mb[m]
            hi = bool(p80 is not None and md and v > p80 and v > md * MIN_GAP)
            d["by"][m].update(rank=i + 1, band=min(4, i * 5 // len(ranked)), high=hi,
                              reasons=reasons(d, m, mb) if hi else [])
        md, q9 = _med(vals), _q(vals, 0.9)
        spread[m] = round(q9 / md, 2) if md and q9 is not None else None
        flat[m] = bool(spread[m] is not None and spread[m] < FLAT)
    for d in days:
        p = d["by"]["per_stop"]
        d["rank"], d["band"], d["high"], d["reasons"] = p["rank"], p["band"], p["high"], p["reasons"]
    work = [d for d in days if not d["skip"]]
    wd = []
    for w in range(7):
        g = [d for d in work if d["wd"] == w]
        if g:
            ps = [d["per_stop"] for d in g if _val(d, "per_stop") is not None]
            rs = [d["ratio"] for d in g if _val(d, "ratio") is not None]
            wd.append({"wd": w, "label": WD[w], "n": len(g), "avg": round(sum(d["cost"] for d in g) / len(g)),
                       "per_stop": round(sum(ps) / len(ps)) if ps else None,
                       "ratio": round(sum(rs) / len(rs), 1) if rs else None})
    nod = [d for d in days if d["skip"] == "no_delivery"]
    noc = [d for d in days if d["skip"] == "no_cost"]
    few = [d for d in days if d.get("few")]
    return {"days": days, "base": _base(days), "months": mbase, "wd": wd, "spread": spread, "flat": flat,
            "min_gap": MIN_GAP, "rare_max": rare_max, "part_labels": PART_LABEL,
            "no_delivery": {"n": len(nod), "cost": sum(d["cost"] for d in nod), "dates": [d["date"] for d in nod]},
            "no_cost": {"n": len(noc), "dates": [d["date"] for d in noc]},
            "few": {"n": len(few), "cost": sum(d["cost"] for d in few), "dates": [d["date"] for d in few], "share": FEW_SHARE, "min": FEW_MIN}}


def apply_rev(stop_rows, line_rows, line_days) -> list:
    """[P8-b-2g-3] 배송 건 순매출 = 판매된 모든 상품 합 (sales_calc.apply_lines와 같은 기준 · 분석·지도 화면과 같음).
    line_rows = [{work_date, stop_key, net}] · line_days = 판매 행이 저장된 날 (그날 판매 행 없는 배송 건 = 0원, 없는 날 = 저장값)."""
    days = {str(d)[:10] for d in line_days}
    by = {(str(r["work_date"])[:10], str(r["stop_key"])): int(r.get("net") or 0) for r in line_rows}
    out = []
    for s in stop_rows:
        d = str(s["work_date"])[:10]
        out.append({**s, "net_revenue": by.get((d, str(s["stop_key"])), 0)} if d in days else s)
    return out


def _hi(v, m):
    return bool(v is not None and m and v > m * HI)


def _lo(v, m):
    return bool(v is not None and m and v < m / HI)


def _fmt(m, v):
    if v is None:
        return "-"
    return f"{v}%" if m == "ratio" else f"{round(v):,}원"


def reasons(d, m, mb) -> list:
    v, md = _val(d, m), mb[m]
    out = [{"key": m, "text": f"{METRIC_LABEL[m]} {_fmt(m, v)} — 같은 달 중앙값 {_fmt(m, md)}의 {v / md:.2f}배"}]
    floor = (mb["cost"] or 0) * 0.02
    up = sorted(((d["parts"][k] - (mb["parts"][k] or 0), k) for k in PART_KEYS), reverse=True)
    up = [(df, k) for df, k in up if df > 0 and df >= floor]
    if up:
        out.append({"key": "parts", "text": "비용 구성 (같은 달 중앙값 대비): "
                    + " · ".join(f"{PART_LABEL[k]} +{round(df):,}원" for df, k in up[:3])})
    if m != "cost" and _lo(d["stops"], mb["stops"]):
        out.append({"key": "stops_low", "text": f"배송 {d['stops']}곳 — 같은 달 평소 {mb['stops']:g}곳보다 적어 건당 비용이 높아짐"})
    elif m == "cost" and _hi(d["stops"], mb["stops"]):
        out.append({"key": "stops_high", "text": f"배송 {d['stops']}곳 — 같은 달 평소 {mb['stops']:g}곳보다 많음 (실적 인센티브 증가)"})
    if m == "ratio" and _lo(d["rev"], mb["rev"]):
        out.append({"key": "rev_low", "text": f"순매출 {d['rev']:,}원 — 같은 달 중앙값 {round(mb['rev']):,}원보다 적음"})
    if _hi(d["km"], mb["km"]):
        out.append({"key": "km", "text": f"이동 {d['km']}km — 같은 달 중앙값 {mb['km']:g}km보다 김"})
    if _hi(d["km_per"], mb["km_per"]):
        out.append({"key": "density", "text": f"건당 이동 {d['km_per']}km — 배송지가 흩어짐 (같은 달 중앙값 {mb['km_per']:g}km)"})
    if d["rare"]:
        names = ", ".join(f"{r['name'] or r['address_id']}(기간 {r['visits']}일{', 진입 ' + str(r['km']) + 'km' if r['km'] else ''})"
                          for r in d["rare"][:3])
        out.append({"key": "rare", "text": f"드문 배송지 {len(d['rare'])}곳: {names}{' 외' if len(d['rare']) > 3 else ''}"})
    return out
# [P8-b-2f] 도로 경로 (route_legs.path) — 순위 보기·상세 공용
def _pt(q):
    if isinstance(q, dict):
        la, ln = q.get("lat", q.get("y")), q.get("lng", q.get("lon", q.get("x")))
    elif isinstance(q, (list, tuple)) and len(q) >= 2:
        ln, la = q[0], q[1]
    else:
        return None
    try:
        la, ln = float(la), float(ln)
    except (TypeError, ValueError):
        return None
    if 30 < ln < 40 and 120 < la < 135:
        la, ln = ln, la
    if not (30 < la < 40 and 120 < ln < 135):
        return None
    return [round(la, 5), round(ln, 5)]


def road_path(v) -> list:
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8", "ignore")
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    if isinstance(v, dict):
        v = v.get("path") or v.get("coords") or v.get("coordinates") or []
    if not isinstance(v, (list, tuple)):
        return []
    return [p for p in (_pt(q) for q in v) if p]


def thin(xs, n=ROAD_MAX):
    if len(xs) <= n:
        return list(xs)
    step = math.ceil(len(xs) / n)
    out = list(xs[::step])
    if out[-1] != xs[-1]:
        out.append(xs[-1])
    return out


SIMPLIFY_M = 4      # [P8-b-2i] 도로 경로 단순화 허용 오차(m) — 꺾이는 점은 남김 (일정 간격 솎기 대신)
PATHS_MAX = 10      # [P8-b-2i] 한 번에 그리는 일자 수 상한


def simplify(path, tol_m=SIMPLIFY_M) -> list:
    """[P8-b-2i] Douglas-Peucker — [[위도, 경도]] 모양 유지하며 점 줄임 (블록 가로지르는 선 방지)."""
    if len(path) < 3:
        return list(path)
    k = math.cos(math.radians(path[0][0]))
    xy = [(p[1] * 111320 * k, p[0] * 111320) for p in path]
    keep = [False] * len(path)
    keep[0] = keep[-1] = True
    stack = [(0, len(path) - 1)]
    tol2 = tol_m * tol_m
    while stack:
        a, b = stack.pop()
        ax, ay = xy[a]
        dx, dy = xy[b][0] - ax, xy[b][1] - ay
        L = dx * dx + dy * dy
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            px, py = xy[i][0] - ax, xy[i][1] - ay
            t = max(0.0, min(1.0, (px * dx + py * dy) / L)) if L else 0.0
            d = (px - t * dx) ** 2 + (py - t * dy) ** 2
            if d > best:
                best, bi = d, i
        if bi > 0 and best > tol2:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, f in zip(path, keep) if f]


def _same(lg) -> bool:
    """[P8-b-2j-5] 이동 없는 구간 = 같은 건물 연속 배송 (route_legs.status 'same' · 거리 0) — 도로 경로가 없는 게 정상."""
    return str(lg.get("status") or "") == "same"


def roads(legs, origin=None) -> dict:
    by: dict = {}
    for lg in legs:
        d = str(lg["route_date"])
        x = by.get(d)
        if x is None:
            st = [round(float(origin["lat"]), 5), round(float(origin["lng"]), 5)] if origin else None
            x = by[d] = {"segs": [], "n": 0, "road": 0, "same": 0, "last": st}
        seg = road_path(lg.get("path"))
        if len(seg) < 2 and _same(lg):   # [P8-b-2j-5] 구간 수에서 빼고 따로 셈 · 점선 안 그림
            x["same"] += 1
            continue
        x["n"] += 1
        to = None
        if lg.get("to_lat") is not None and lg.get("to_lng") is not None and lg.get("status") != "unreachable":
            to = [round(float(lg["to_lat"]), 5), round(float(lg["to_lng"]), 5)]
        if len(seg) >= 2:
            x["road"] += 1
            x["segs"].append({"road": True, "path": seg})
            x["last"] = seg[-1]
        elif to is not None:
            if x["last"] is not None and x["last"] != to:
                x["segs"].append({"road": False, "path": [x["last"], to]})
            x["last"] = to
    for x in by.values():
        x.pop("last", None)
    return by
COV_TYPES = ("array", "null", None)   # [P8-b-2j-1] path_type이 이 안이면 본문 없이 판정


def road_cov(legs) -> dict:
    """[P8-b-2j-1] 순위 보기 일자별 저장 도로 구간 수 — path 본문 대신 SQL path_type·path_n. roads()와 같은 판정 (점 2개 이상 = 도로)."""
    by: dict = {}
    for lg in legs:
        x = by.setdefault(str(lg["route_date"]), {"n": 0, "road": 0, "same": 0})
        if _same(lg) and not (lg.get("path_type") == "array" and int(lg.get("path_n") or 0) >= 2):   # [P8-b-2j-5]
            x["same"] += 1
            continue
        x["n"] += 1
        if lg.get("path_type") == "array" and int(lg.get("path_n") or 0) >= 2:
            x["road"] += 1
    return by
# END analysis_route_calc.py
