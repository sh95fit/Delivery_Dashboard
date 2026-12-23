"""[P8-b-2d · P8-b-2e] 노선 일자별 비용 순위 · 비싼 이유."""
from app.services import analysis_route_calc as rc


def _stops(d, n, rev=50000):
    return [{"work_date": d, "stop_key": f"{d}-{i}", "address_id": i, "address_name": f"A{i}",
             "net_revenue": rev, "cancelled": False} for i in range(n)]


def _cost(d, labor, inc=0, extras=0):
    return {"work_date": d, "cost_total": labor + inc + extras, "labor": labor, "incentive": inc, "extras": extras}


def test_per_stop_rank_high_skip_days():
    ds = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]
    cost = [_cost(d, 90000, 10000) for d in ds]
    cost[2] = _cost(ds[2], 90000, 10000, 20000)
    cost.append(_cost("2026-11-07", 100000))            # 배송 없는 근무일
    stops = _stops("2026-11-09", 5)                      # 비용 0원 배송일
    for d in ds:
        stops += _stops(d, 4 if d == ds[2] else 10)
    stops.append({"work_date": ds[2], "stop_key": "c", "address_id": 1, "address_name": "A1", "net_revenue": 0, "cancelled": True})
    out = rc.build(cost, stops, [])
    by = {d["date"]: d for d in out["days"]}
    hot = by[ds[2]]
    assert hot["stops"] == 4 and hot["per_stop"] == 30000
    assert hot["by"]["per_stop"]["rank"] == 1 and hot["by"]["per_stop"]["high"] and hot["rank"] == 1
    assert {"per_stop", "parts", "stops_low"} <= {r["key"] for r in hot["by"]["per_stop"]["reasons"]}
    assert hot["by"]["cost"]["high"]
    assert not any(by[d]["by"]["per_stop"]["high"] for d in ds if d != ds[2])
    off = by["2026-11-07"]
    assert off["no_delivery"] and off["by"]["per_stop"]["rank"] is None and off["by"]["cost"]["rank"] is None
    assert by["2026-11-09"]["skip"] == "no_cost" and by["2026-11-09"]["by"]["per_stop"]["rank"] is None
    assert out["no_delivery"] == {"n": 1, "cost": 100000, "dates": ["2026-11-07"]}
    assert out["no_cost"] == {"n": 1, "dates": ["2026-11-09"]}
    assert sum(d["cost"] for d in out["days"]) == 620000
    assert all(sum(d["parts"].values()) == d["cost"] for d in out["days"])
    assert out["months"]["2026-11"]["n"] == 7 and out["months"]["2026-11"]["n_work"] == 5


def test_month_proration_not_high():
    cost, stops = [], []
    for i in range(1, 6):
        for m, labor in (("09", 136000), ("10", 125000)):
            d = f"2026-{m}-0{i}"
            cost.append(_cost(d, labor, 20000))
            stops += _stops(d, 10)
    out = rc.build(cost, stops, [])
    top5 = sorted(out["days"], key=lambda d: d["by"]["cost"]["rank"])[:5]
    assert {d["month"] for d in top5} == {"2026-09"}
    assert not any(d["by"][m]["high"] for d in out["days"] for m in rc.METRICS)
    assert out["flat"]["cost"] and out["months"]["2026-09"]["cost"] == 156000


def test_rare_visits_and_leg_km():
    ds = [f"2026-11-{i:02d}" for i in range(2, 10)]
    cost = [_cost(d, 100000) for d in ds]
    stops = []
    for d in ds:
        stops += _stops(d, 5)
    for d in ("2026-11-03", "2026-11-05", "2026-11-07"):
        stops.append({"work_date": d, "stop_key": f"{d}-y", "address_id": 50, "address_name": "가끔", "net_revenue": 1000, "cancelled": False})
    stops.append({"work_date": "2026-11-05", "stop_key": "x", "address_id": 99, "address_name": "먼곳", "net_revenue": 1000, "cancelled": False})
    legs = [{"route_date": "2026-11-05", "seq": 3, "to_lat": 37.5, "to_lng": 127.0, "distance_m": 4200, "status": "ok", "to_stop_ids": ["x"]}]
    out = rc.build(cost, stops, legs)
    d = {x["date"]: x for x in out["days"]}["2026-11-05"]
    assert out["rare_max"] == 2
    assert d["rare"] == [{"address_id": 99, "name": "먼곳", "visits": 1, "km": 4.2}]
