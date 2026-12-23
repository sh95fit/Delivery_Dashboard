import sys
R = []
def E(p, old, new): R.append((p, old, new))

# ---- analysis_map_calc: 점에 이동·처리·추가 소요 시간 · 방문일 누적 (금액 계산 불변)
C = "backend/app/services/analysis_map_calc.py"
E(C, '"accounts": {}, "mgrs": Counter()})',
  '"accounts": {}, "mgrs": Counter(),\n'
  '                                    "move_ms": 0, "dwell_ms": 0, "extra_ms": 0, "vdays": set()})   # [P8-b-2b]')
E(C, '        x["dist_m"] += d\n',
  '        x["dist_m"] += d\n'
  '        x["move_ms"] += _i(r.get("drive_ms")) + _i(r.get("entry_ms"))   # [P8-b-2b] 왜 분해용 시간\n'
  '        x["dwell_ms"] += _i(r.get("dwell_ms"))\n'
  '        x["extra_ms"] += _i(r.get("extra_ms"))\n')
E(C, '            x["n"] += 1\n',
  '            x["n"] += 1\n            x["vdays"].add(str(r.get("work_date")))   # [P8-b-2b] 방문일\n')
E(C, '"accounts": p["accounts"]})',
  '"accounts": p["accounts"],\n'
  '                    "move_ms": p.get("move_ms", 0), "dwell_ms": p.get("dwell_ms", 0), "extra_ms": p.get("extra_ms", 0),\n'
  '                    "visit_days": len(p.get("vdays") or ())})   # [P8-b-2b]')

# ---- analysis_map: 처리 시간 읽기 · 해석 붙이기 · 출발지 격자 · 검산
M = "backend/app/services/analysis_map.py"
E(M, "from app.services import analysis_map_calc as mc\n",
  "from app.services import analysis_map_calc as mc\nfrom app.services import analysis_map_insight as mi   # [P8-b-2b] 유형·왜·구·출발지 격자\n")
E(M, "c.drive_ms, c.entry_ms, c.extra_ms, c.fuel, c.flags", "c.drive_ms, c.entry_ms, c.extra_ms, c.dwell_ms, c.fuel, c.flags")
E(M, 'def map_view(frm: date, to: date, meal: str = "all", est: bool = False) -> dict:',
  'def _origin(notes: list) -> dict | None:\n'
  '    """[P8-b-2b] 격자 기준점 = 현재 출발지(물류센터). 실패하면 출발지 격자만 생략 (점·구는 그대로)."""\n'
  '    try:\n'
  '        from app.services import route_leg_service as rls\n'
  '        o = rls._origin()\n'
  '        return {"lat": float(o["lat"]), "lng": float(o["lng"])}\n'
  '    except Exception:  # noqa: BLE001\n'
  '        logger.exception("출발지 좌표 조회 실패")\n'
  '        notes.append("출발지 좌표를 읽지 못해 출발지 기준 격자를 생략했습니다")\n'
  '        return None\n\n\n'
  'def map_view(frm: date, to: date, meal: str = "all", est: bool = False) -> dict:')
E(M, '        q["route_name"] = mgr_name.get(q["route"]) if q["route"] is not None else None\n',
  '        q["route_name"] = mgr_name.get(q["route"]) if q["route"] is not None else None\n'
  '    ins = mi.insight(pts, avg, days, mgr_name)   # [P8-b-2b] 점마다 type·reasons·why · 유형 요약 · 구\n')
E(M, '    out = {\n        "meta": {**an._meta(x, meal), "est": use_est},',
  '    origin = _origin(x["notes"])   # [P8-b-2b]\n'
  '    gm = {str(s): mi.grid_m(pts, s, avg, days, origin) for s in mi.GRID_SIZES} if origin else {}\n'
  '    on_map = sum(q["cost"] for q in pts if q.get("lat") is not None)\n'
  '    gchk = max((abs(sum(c["cost"] for c in v) - on_map) for v in gm.values()), default=0)\n'
  '    out = {\n        "meta": {**an._meta(x, meal), "est": use_est},')
E(M, '        "grid": {str(s): mc.grid(pts, s, avg, days) for s in mc.GRIDS},',
  '        "grid": {str(s): mc.grid(pts, s, avg, days) for s in mc.GRIDS},\n'
  '        "types": ins["types"], "base": ins["base"], "gu": ins["gu"], "origin": origin, "grid_m": gm,   # [P8-b-2b]')
E(M, '"checks": {"total":', '"checks": {"gu": ins["check"], "grid": gchk, "total":')

if "[P8-b-2b]" in open(M, encoding="utf-8").read():
    sys.exit("중단: 이미 적용됨")
files = {}
for p, old, new in R:
    if p not in files:
        raw = open(p, encoding="utf-8", newline="").read()
        files[p] = [raw, "\r\n" in raw]
    txt, crlf = files[p]
    o, n = (old.replace("\n", "\r\n"), new.replace("\n", "\r\n")) if crlf else (old, new)
    if txt.count(o) != 1:
        sys.exit(f"중단: {p} 기준 위치 {txt.count(o)}곳 — {old[:60]!r}")
    files[p][0] = txt.replace(o, n)

INS = r'''"""[P8-b-2b] 매출·비용 지도 해석 — 순수 함수 (DB 없음, 단위 테스트 대상). 금액 = 지도 점(analysis_map_calc.finish) 그대로.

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
GRID_SIZES = (500, 1000, 3000, 5000, 10000, 15000, 20000)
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
'''
TEST = r'''"""[P8-b-2b] 지도 해석 — 유형 · 왜(요인 합 = 초과 비용) · 구 · 출발지 격자."""
from collections import Counter

from app.services import analysis_map_calc as mc
from app.services import analysis_map_insight as mi

O = {"lat": 37.5, "lng": 127.0}


def _raw(aid, gu, lat, lng, rev, direct, n, km, dwell=2, vdays=10, mk=7):
    return {"address_id": aid, "name": f"P{aid}", "gu": gu, "lat": lat, "lng": lng, "rev": rev, "direct": direct,
            "common": direct // 10, "est": 0, "n": n, "dist_m": int(km * 1000 * n), "accounts": {},
            "mgrs": Counter({mk: n}), "move_ms": 0, "dwell_ms": int(dwell * 60000 * n), "extra_ms": 0,
            "vdays": {f"d{i}" for i in range(vdays)}}


def _pts():
    raw = [_raw(1, "강남구", 37.5, 127.0, 1_000_000, 50_000, 20, 1.0),
           _raw(2, "강남구", 37.501, 127.001, 800_000, 45_000, 20, 1.2),
           _raw(3, "서초구", 37.49, 127.01, 100_000, 60_000, 10, 9.0),
           _raw(4, "서초구", 37.48, 127.02, 0, 20_000, 5, 2.0),
           _raw(5, "동작구", 37.51, 126.95, 300_000, 40_000, 20, 1.1, dwell=30),
           _raw(6, "동작구", 37.512, 126.951, 200_000, 30_000, 2, 1.0, vdays=2)]
    raw += [_raw(i, "강남구", 37.5 + i * 1e-4, 127.0, 900_000, 40_000, 20, 1.0) for i in range(7, 17)]
    pts, avg = mc.finish(raw, use_est=False, days=20)
    return pts, avg


def test_types_and_why_exact():
    pts, avg = _pts()
    ins = mi.insight(pts, avg, 20, {7: "A"})
    by = {p["address_id"]: p for p in pts}
    assert [by[k]["type"] for k in (1, 2, 3, 4, 5, 6, 7)] == ["normal", "normal", "far", "zero", "dwell", "rare", "good"]
    assert "small" in by[3]["reasons"] and "small" in by[5]["reasons"]
    for p in pts:
        w = p["why"]
        assert w["cost"] + w["rev"] == p["excess"] and w["direct"] + w["common"] + w["other"] == w["cost"]
    assert by[3]["why"]["rev"] > 0 and by[1]["why"]["rev"] < 0   # 건당 매출 낮음 = 매출 요인 +
    assert sum(t["n"] for t in ins["types"]) == len(pts) and ins["check"] == 0
    assert {g["gu"] for g in ins["gu"]} == {"강남구", "서초구", "동작구"} and ins["base"]["km_q"] == 1.2


def test_grid_m_origin():
    pts, avg = _pts()
    mi.insight(pts, avg, 20)
    total = sum(p["cost"] for p in pts)
    for s in mi.GRID_SIZES:
        g = mi.grid_m(pts, s, avg, 20, O)
        assert sum(c["cost"] for c in g) == total and sum(c["addr"] for c in g) == len(pts)
    g = {c["key"]: c for c in mi.grid_m(pts, 500, avg, 20, O)}
    c0 = g["0:0"]
    assert c0["label"] == "북1·동1" and c0["dist_km"] == 0.4 and c0["bounds"][0] <= 37.5 < c0["bounds"][2]
    assert mi.cell_of(37.51, 126.95, 1000, O) == (1, -5) and mi.label(1, -5) == "북2·서5"
'''
for p, (txt, _) in files.items():
    open(p, "w", encoding="utf-8", newline="").write(txt)
open("backend/app/services/analysis_map_insight.py", "w", encoding="utf-8", newline="\n").write(INS)
open("backend/tests/test_analysis_map_insight.py", "w", encoding="utf-8", newline="\n").write(TEST)
print("적용 완료: 2파일 수정 + 2파일 생성")
