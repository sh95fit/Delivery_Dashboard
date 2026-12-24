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


def test_few_stop_day_excluded_from_per_stop():   # [P8-b-2f]
    ds = [f"2026-09-{i:02d}" for i in range(1, 8)]
    cost = [_cost(d, 120000, 20000) for d in ds]
    stops = []
    for d in ds:
        stops += _stops(d, 1 if d == ds[3] else 28)
    out = rc.build(cost, stops, [])
    by = {d["date"]: d for d in out["days"]}
    few = by[ds[3]]
    assert few["few"] and few["few_limit"] == 7
    assert few["by"]["per_stop"]["rank"] is None and few["by"]["ratio"]["rank"] is None
    assert few["by"]["cost"]["rank"] is not None
    assert out["few"]["n"] == 1 and out["few"]["cost"] == 140000 and out["few"]["dates"] == [ds[3]]
    assert out["months"]["2026-09"]["stops"] == 28 and out["months"]["2026-09"]["per_stop"] == 5000
    assert not any(d["by"]["per_stop"]["high"] for d in out["days"])
    assert sum(d["cost"] for d in out["days"]) == 980000


def test_road_path_and_roads():   # [P8-b-2f]
    assert rc.road_path('[[127.01, 37.5], [127.02, 37.51]]') == [[37.5, 127.01], [37.51, 127.02]]
    assert rc.road_path([{"lat": 37.5, "lng": 127.0}]) == [[37.5, 127.0]]
    assert rc.road_path({"path": [[37.5, 127.0]]}) == [[37.5, 127.0]]
    assert rc.road_path(None) == [] and rc.road_path("x") == []
    legs = [{"route_date": "2026-11-02", "seq": 1, "path": [[127.0, 37.5], [127.01, 37.505]], "to_lat": 37.505, "to_lng": 127.01, "status": "ok"},
            {"route_date": "2026-11-02", "seq": 2, "path": None, "to_lat": 37.51, "to_lng": 127.02, "status": "ok"},
            {"route_date": "2026-11-02", "seq": 3, "path": None, "to_lat": 37.6, "to_lng": 127.1, "status": "unreachable"}]
    r = rc.roads(legs, {"lat": 37.49, "lng": 126.99})["2026-11-02"]
    assert r["n"] == 3 and r["road"] == 1
    assert [g["road"] for g in r["segs"]] == [True, False]
    assert r["segs"][1]["path"] == [[37.505, 127.01], [37.51, 127.02]]
    assert len(rc.thin(list(range(1000)), 200)) <= 201 and rc.thin([1, 2], 200) == [1, 2]


def test_apply_rev_lines():   # [P8-b-2g-3] 판매된 모든 상품 기준 (까치공인중개사사무소 2026-10-20 사례)
    stops = [{"work_date": "2026-10-20", "stop_key": "a", "net_revenue": 56000},
             {"work_date": "2026-10-20", "stop_key": "b", "net_revenue": 1000},
             {"work_date": "2026-10-21", "stop_key": "c", "net_revenue": 7000}]
    lines = [{"work_date": "2026-10-20", "stop_key": "a", "net": 102947}]
    out = rc.apply_rev(stops, lines, ["2026-10-20"])
    assert [x["net_revenue"] for x in out] == [102947, 0, 7000]
    assert stops[0]["net_revenue"] == 56000
    assert rc.apply_rev(stops, [], []) == stops
