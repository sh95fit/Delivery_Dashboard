"""[P8-b-2d] 노선 일자별 비용 순위 · 비싼 이유."""
from app.services import analysis_route_calc as rc


def _stops(d, n):
    return [{"work_date": d, "stop_key": f"{d}-{i}", "address_id": i, "address_name": f"A{i}",
             "net_revenue": 50000, "cancelled": False} for i in range(n)]


def test_rank_band_reasons_total():
    cost = [{"work_date": "2026-11-02", "cost_total": 100000, "extras": 5000},
            {"work_date": "2026-11-03", "cost_total": 200000, "extras": 40000},
            {"work_date": "2026-11-04", "cost_total": 110000, "extras": 6000}]
    stops = _stops("2026-11-02", 10) + _stops("2026-11-03", 6) + _stops("2026-11-04", 10)
    stops.append({"work_date": "2026-11-03", "stop_key": "c", "address_id": 1, "address_name": "A1",
                  "net_revenue": 0, "cancelled": True})
    legs = [{"route_date": "2026-11-03", "seq": 1, "to_lat": 37.5, "to_lng": 127.0, "distance_m": 30000, "status": "ok"},
            {"route_date": "2026-11-02", "seq": 1, "to_lat": 37.5, "to_lng": 127.0, "distance_m": 10000, "status": "ok"}]
    out = rc.build(cost, stops, legs)
    by = {d["date"]: d for d in out["days"]}
    assert [d["date"] for d in out["days"]] == ["2026-11-02", "2026-11-03", "2026-11-04"]
    assert by["2026-11-03"]["rank"] == 1 and by["2026-11-03"]["band"] == 0 and by["2026-11-02"]["rank"] == 3
    assert by["2026-11-03"]["stops"] == 6   # 취소 제외
    assert {"cost", "extras", "stops_low", "km"} <= {r["key"] for r in by["2026-11-03"]["reasons"]}
    assert sum(d["cost"] for d in out["days"]) == 410000 and out["base"]["n"] == 3
    assert all(r["key"] != "cost" for r in by["2026-11-02"]["reasons"])


def test_rare_needs_five_days():
    cost = [{"work_date": f"2026-11-0{i}", "cost_total": 100000, "extras": 0} for i in range(2, 9)]
    stops = []
    for i in range(2, 9):
        stops += _stops(f"2026-11-0{i}", 5)
    stops.append({"work_date": "2026-11-05", "stop_key": "x", "address_id": 99, "address_name": "먼곳",
                  "net_revenue": 1000, "cancelled": False})
    out = rc.build(cost, stops, [])
    d = {x["date"]: x for x in out["days"]}["2026-11-05"]
    assert [r["address_id"] for r in d["rare"]] == [99] and any(r["key"] == "rare" for r in d["reasons"])
