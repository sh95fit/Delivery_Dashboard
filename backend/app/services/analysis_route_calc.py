"""[P8-b-2d] 노선 일자별 비용 순위 · 비싼 이유 — 순수 함수 (DB 없음, 단위 테스트 대상).

- 일 비용 = fact_cost_day 그 노선·그날 물류비 전체 (물류비 화면과 같은 금액, 식사 구분 없음)
- 비교 기준 = 같은 기간 이 노선 운행일 중앙값. 높음 = 중앙값 × 1.15 초과
- 평소 안 가는 곳 = 방문일 ÷ 운행일 30% 미만 (운행일 5일 이상일 때만)
"""
from __future__ import annotations

from datetime import date
from statistics import median

WD = "월화수목금토일"
HI = 1.15
RARE = 0.3
RARE_MIN_DAYS = 5


def _med(xs):
    xs = [x for x in xs if x is not None]
    return median(xs) if xs else None


def _new(d):
    return {"date": d, "cost": 0, "extras": 0, "rev": 0, "dist_m": 0, "keys": set(), "addr": {}, "line": []}


def build(cost_rows, stop_rows, leg_rows) -> dict:
    by: dict = {}
    for r in cost_rows:
        x = by.setdefault(str(r["work_date"]), _new(str(r["work_date"])))
        x["cost"] += int(r.get("cost_total") or 0)
        x["extras"] += int(r.get("extras") or 0)
    for s in stop_rows:
        if s.get("cancelled"):
            continue
        x = by.setdefault(str(s["work_date"]), _new(str(s["work_date"])))
        x["keys"].add(str(s["stop_key"]))
        x["rev"] += int(s.get("net_revenue") or 0)
        if s.get("address_id") is not None:
            x["addr"][int(s["address_id"])] = s.get("address_name")
    for lg in leg_rows:
        x = by.setdefault(str(lg["route_date"]), _new(str(lg["route_date"])))
        x["dist_m"] += int(lg.get("distance_m") or 0)
        if lg.get("to_lat") is not None and lg.get("status") != "unreachable":
            x["line"].append([round(float(lg["to_lat"]), 5), round(float(lg["to_lng"]), 5)])
    live = [x for x in by.values() if x["cost"] or x["keys"]]
    freq: dict = {}
    for x in live:
        for a in x["addr"]:
            freq[a] = freq.get(a, 0) + 1
    nd = sum(1 for x in live if x["keys"])
    days = []
    for x in live:
        n = len(x["keys"])
        km = round(x["dist_m"] / 1000, 1) if x["dist_m"] else None
        rare = [{"address_id": a, "name": nm} for a, nm in x["addr"].items()
                if nd >= RARE_MIN_DAYS and freq[a] / nd < RARE]
        days.append({"date": x["date"], "wd": date.fromisoformat(x["date"]).weekday(), "cost": x["cost"],
                     "extras": x["extras"], "stops": n, "addr": len(x["addr"]), "rev": x["rev"],
                     "ratio": round(x["cost"] * 100 / x["rev"], 1) if x["rev"] > 0 else None,
                     "km": km, "km_per": round(km / n, 2) if km and n else None,
                     "per_stop": round(x["cost"] / n) if n else None, "rare": rare, "line": x["line"]})
    days.sort(key=lambda d: -d["cost"])
    for i, d in enumerate(days):
        d["rank"], d["band"] = i + 1, min(4, i * 5 // len(days))
    base = {k: _med([d[k] for d in days]) for k in ("cost", "stops", "km", "km_per", "extras", "rev", "per_stop")}
    base["n"] = len(days)
    wd = []
    for w in range(7):
        g = [d["cost"] for d in days if d["wd"] == w]
        if g:
            wd.append({"wd": w, "label": WD[w], "n": len(g), "avg": round(sum(g) / len(g))})
    wavg = {w["wd"]: w["avg"] for w in wd}
    for d in days:
        d["reasons"] = reasons(d, base, wavg)
    days.sort(key=lambda d: d["date"])
    return {"days": days, "base": base, "wd": wd}


def _hi(v, m):
    return bool(v is not None and m and v > m * HI)


def _lo(v, m):
    return bool(v is not None and m and v < m / HI)


def reasons(d, b, wavg) -> list:
    out = []
    if _hi(d["cost"], b["cost"]):
        out.append({"key": "cost", "text": f"일 비용 {d['cost']:,}원 — 이 노선 중앙값 {round(b['cost']):,}원의 {d['cost'] / b['cost']:.2f}배"})
    if _lo(d["stops"], b["stops"]):
        out.append({"key": "stops_low", "text": f"배송 {d['stops']}곳 — 평소 {b['stops']:g}곳보다 적어 건당 비용이 높음"})
    elif _hi(d["stops"], b["stops"]):
        out.append({"key": "stops_high", "text": f"배송 {d['stops']}곳 — 평소 {b['stops']:g}곳보다 많음"})
    if _hi(d["km"], b["km"]):
        out.append({"key": "km", "text": f"이동 {d['km']}km — 중앙값 {b['km']:g}km보다 김"})
    if _hi(d["km_per"], b["km_per"]):
        out.append({"key": "density", "text": f"건당 이동 {d['km_per']}km — 배송지가 흩어짐 (중앙값 {b['km_per']:g}km)"})
    if d["extras"] > 0 and _hi(d["extras"], b["extras"] or 1):
        out.append({"key": "extras", "text": f"부가 비용(대기·복귀·경로 이탈 등) {d['extras']:,}원 — 중앙값 {round(b['extras'] or 0):,}원"})
    if d["rare"]:
        names = ", ".join(str(r["name"] or r["address_id"]) for r in d["rare"][:3])
        out.append({"key": "rare", "text": f"평소 안 가는 배송지 {len(d['rare'])}곳: {names}{' 외' if len(d['rare']) > 3 else ''}"})
    w = wavg.get(d["wd"])
    if _hi(w, b["cost"]):
        out.append({"key": "weekday", "text": f"{WD[d['wd']]}요일 — 요일 평균 {w:,}원으로 비용이 높은 요일"})
    return out
# END analysis_route_calc.py
