"""[P8-b-2b] 매출·비용 지도 해석 — 순수 함수 (DB 없음, 단위 테스트 대상). 금액 = 지도 점(analysis_map_calc.finish) 그대로.

- 유형: 배송지마다 1개(우선순위 TYPES 순) + 해당 사유 전부(reasons). 기준값 = 이 기간 배송지 분포 → base로 화면에 표시
- 왜: 초과 비용 = 비용 요인 + 매출 요인 (원 단위 정확히 같음). 기준 = 이 기간 전체 건당 비용·건당 매출
    초과 = n×(건당 비용 − 기준 건당 비용) + n×평균 비율×(기준 건당 매출 − 건당 매출)
    기준 건당 비용 = 기준 건당 매출 × 평균 비율 → 두 항 합 = 물류비 − 순매출 × 평균 비율
- 구: 배송지 점 합계. 격자: 출발지 기준 정북 정사각형 (한 변 미터, 등장방형 근사 · 서울 범위 오차 0.1% 미만)
"""
from __future__ import annotations

import math
from collections import Counter

from app.services.analysis_map_calc import band

HIGH, GOOD = 1.25, 0.8          # 지도 색 구간 경계와 같음
FAR_Q = DWELL_Q = 0.9           # 상위 10%
SMALL_Q = 0.25                  # 하위 25%
RARE = 0.2                      # 방문일 ÷ 영업일
NO_GU = "구 미확인"
TYPES = (
    ("zero", "매출 없음", "순매출 0원 이하 — 비용만 발생"),
    ("far", "원거리", "건당 이동 거리 상위 10% · 평균 대비 1.25배 초과"),
    ("dwell", "현장 지체", "건당 처리 시간 상위 10% · 1.25배 초과"),
    ("rare", "저빈도", "방문일이 영업일의 20% 미만 · 1.25배 초과"),
    ("small", "소량", "건당 매출 하위 25% · 1.25배 초과"),
    ("high", "기타 고비용", "1.25배 초과 · 위 사유 해당 없음"),
    ("normal", "평균 수준", "평균의 0.8~1.25배"),
    ("good", "효율 우수", "평균의 0.8배 이하"),
)
GRID_SIZES = (500, 1000, 3000, 5000)   # [P8-b-2d] 화면 = 5km까지
M_PER_DEG = math.pi * 6_371_008.8 / 180   # 위도 1도 (m)


def _q(xs, f):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[max(0, min(len(xs) - 1, math.ceil(f * len(xs)) - 1))]


def _r(v, d=0):
    return None if v is None else (round(v) if d == 0 else round(v, d))


def _base(points, avg, days):
    n = sum(p["n"] for p in points)
    tot = {k: sum(p[k] for p in points) for k in ("rev", "cost", "direct", "common")}
    other = tot["cost"] - tot["direct"] - tot["common"]
    live = [p for p in points if p["rev"] > 0 and p["n"] > 0]
    km = [p.get("km_per") for p in live]
    dw = [p.get("dwell_ms", 0) / p["n"] / 60000 for p in live]
    rp = [p["rev"] / p["n"] for p in live]
    per = (lambda v: v / n) if n else (lambda v: 0.0)
    th = {"d": per(tot["direct"]), "c": per(tot["common"]), "o": per(other),
          "km_med": _q(km, .5), "km_q": _q(km, FAR_Q), "dw_med": _q(dw, .5), "dw_q": _q(dw, DWELL_Q),
          "rp_med": _q(rp, .5), "rp_q": _q(rp, SMALL_Q)}
    base = {"n": n, "days": days, "avg_ratio": round(avg * 100, 2) if avg else None,
            "rev_per": _r(per(tot["rev"])), "cost_per": _r(per(tot["cost"])), "direct_per": _r(th["d"]),
            "common_per": _r(th["c"]), "other_per": _r(th["o"]),
            "km_med": th["km_med"], "km_q": th["km_q"], "dwell_med": _r(th["dw_med"], 1), "dwell_q": _r(th["dw_q"], 1),
            "rev_med": _r(th["rp_med"]), "rev_q": _r(th["rp_q"]), "rare": RARE, "high": HIGH, "good": GOOD,
            "q": {"far": FAR_Q, "dwell": DWELL_Q, "small": SMALL_Q}}
    return th, base


def _cond(p, th, days):
    n = p["n"]
    v = {"km": p.get("km_per"), "dwell": p.get("dwell_ms", 0) / n / 60000 if n else None,
         "rev": p["rev"] / n if n else None, "visit_rate": p.get("visit_days", 0) / days if days and n else None}

    def over(x, med, q):
        return x is not None and med is not None and q is not None and x >= q and x > med

    def under(x, med, q):
        return x is not None and med is not None and q is not None and x <= q and x < med
    c = {"far": over(v["km"], th["km_med"], th["km_q"]), "dwell": over(v["dwell"], th["dw_med"], th["dw_q"]),
         "rare": v["visit_rate"] is not None and v["visit_rate"] < RARE,
         "small": under(v["rev"], th["rp_med"], th["rp_q"])}
    return c, v


def _why(p, th, v):
    c, n = p["cost"], p["n"]
    other = c - p["direct"] - p["common"]
    if n:
        d, cm, o = round(p["direct"] - n * th["d"]), round(p["common"] - n * th["c"]), round(other - n * th["o"])
    else:
        d, cm, o = p["direct"], p["common"], other
    cf = d + cm + o
    return {"cost": cf, "direct": d, "common": cm, "other": o, "rev": p["excess"] - cf,
            "per": {"rev": _r(v["rev"]), "cost": round(c / n) if n else None, "km": v["km"], "dwell": _r(v["dwell"], 1),
                    "visit_rate": _r(v["visit_rate"] * 100, 1) if v["visit_rate"] is not None else None,
                    "visit_days": p.get("visit_days", 0)}}


def classify(points, avg, days):
    """점마다 type · reasons · why 붙임 (금액 불변). 반환 base(화면 표시용 기준값)."""
    th, base = _base(points, avg, days)
    for p in points:
        c, v = _cond(p, th, days)
        mul = p.get("mul") or 0
        if p["rev"] <= 0:
            rs = ["zero"] + [k for k in ("far", "dwell", "rare") if c[k]]
        elif mul > HIGH:
            rs = [k for k in ("far", "dwell", "rare", "small") if c[k]] or ["high"]
        else:
            rs = ["normal"] if mul > GOOD else ["good"]
        p["type"], p["reasons"], p["why"] = rs[0], rs, _why(p, th, v)
    return base


def by_gu(points, avg, days, names):
    g: dict = {}
    for p in points:
        x = g.setdefault(p.get("gu") or NO_GU, {"rev": 0, "cost": 0, "n": 0, "addr": 0, "dist_m": 0, "excess": 0,
                                                "types": Counter(), "mgrs": Counter(), "pts": []})
        for f in ("rev", "cost", "n", "dist_m", "excess"):
            x[f] += p[f]
        x["addr"] += 1
        x["types"][p.get("type")] += 1
        for mk, cnt in p.get("routes") or []:
            x["mgrs"][mk] += cnt
        x["pts"].append(p)
    out = []
    for k, x in g.items():
        mul = round(x["cost"] / x["rev"] / avg, 2) if x["rev"] > 0 and avg else None
        tv = sum(x["mgrs"].values())
        out.append({"gu": k, "rev": x["rev"], "cost": x["cost"], "n": x["n"], "addr": x["addr"], "excess": x["excess"],
                    "ratio": round(x["cost"] * 100 / x["rev"], 2) if x["rev"] > 0 else None, "mul": mul,
                    "band": band(mul) if x["rev"] > 0 else None,
                    "per_day": round(x["n"] / days, 2) if days else None,
                    "km_per": round(x["dist_m"] / x["n"] / 1000, 2) if x["n"] else None,
                    "types": {t: c for t, c in x["types"].items() if t},
                    "top": [{"address_id": p["address_id"], "name": p["name"], "excess": p["excess"],
                             "type": p.get("type"), "mul": p.get("mul")}
                            for p in sorted(x["pts"], key=lambda q: -q["excess"])[:5]],
                    "mgrs": [{"key": mk, "name": names.get(mk) or f"계정 {mk}", "n": c,
                              "share": round(c * 100 / tv, 1) if tv else None} for mk, c in x["mgrs"].most_common(5)]})
    return sorted(out, key=lambda r: -r["excess"])


def insight(points, avg, days, names=None):
    base = classify(points, avg, days)
    types = []
    for k, label, desc in TYPES:
        g = [p for p in points if p["type"] == k]
        types.append({"key": k, "label": label, "desc": desc, "n": len(g), "rev": sum(p["rev"] for p in g),
                      "cost": sum(p["cost"] for p in g), "excess": sum(p["excess"] for p in g)})
    gu = by_gu(points, avg, days, names or {})
    return {"types": types, "base": base, "gu": gu,
            "check": sum(r["cost"] for r in gu) - sum(p["cost"] for p in points)}


def _kx(o):
    return M_PER_DEG * math.cos(math.radians(o["lat"]))


def cell_of(lat, lng, size, o):
    """(북 방향 칸 번호 i, 동 방향 칸 번호 j). 출발지가 (0, 0) 칸의 남서 모서리."""
    return math.floor((lat - o["lat"]) * M_PER_DEG / size), math.floor((lng - o["lng"]) * _kx(o) / size)


def label(i, j):
    ns = f"북{i + 1}" if i >= 0 else f"남{-i}"
    ew = f"동{j + 1}" if j >= 0 else f"서{-j}"
    return f"{ns}·{ew}"


def grid_m(points, size, avg, days, o):
    kx = _kx(o)
    g: dict = {}
    for p in points:
        if p.get("lat") is None or p.get("lng") is None:
            continue
        c = g.setdefault(cell_of(p["lat"], p["lng"], size, o),
                         {"rev": 0, "cost": 0, "n": 0, "dist_m": 0, "addr": 0, "gu": Counter(), "types": Counter(), "top": None})
        for f in ("rev", "cost", "n", "dist_m"):
            c[f] += p[f]
        c["addr"] += 1
        if p.get("gu"):
            c["gu"][p["gu"]] += 1
        c["types"][p.get("type")] += 1
        if c["top"] is None or p["excess"] > c["top"]["excess"]:
            c["top"] = p
    out = []
    for (i, j), c in g.items():
        mul = round(c["cost"] / c["rev"] / avg, 2) if c["rev"] > 0 and avg else None
        t = c["top"]
        out.append({"key": f"{i}:{j}", "label": label(i, j),
                    "bounds": [o["lat"] + i * size / M_PER_DEG, o["lng"] + j * size / kx,
                               o["lat"] + (i + 1) * size / M_PER_DEG, o["lng"] + (j + 1) * size / kx],
                    "dist_km": round(math.hypot((i + .5) * size, (j + .5) * size) / 1000, 1),
                    "gu": [k for k, _ in c["gu"].most_common(3)], "addr": c["addr"],
                    "rev": c["rev"], "cost": c["cost"], "n": c["n"], "mul": mul, "band": band(mul) if c["rev"] > 0 else None,
                    "excess": int(round(c["cost"] - c["rev"] * avg)) if avg else c["cost"],
                    "per_day": round(c["n"] / days, 2) if days else None,
                    "km_per": round(c["dist_m"] / c["n"] / 1000, 2) if c["n"] else None,
                    "types": {k: v for k, v in c["types"].items() if k},
                    "top": {"address_id": t["address_id"], "name": t["name"], "excess": t["excess"]} if t else None})
    return sorted(out, key=lambda r: -r["rev"])
# END analysis_map_insight.py
