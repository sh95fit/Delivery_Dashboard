"""[P8-b-2d · P8-b-2e] 노선 일자별 경로·비용 순위 조회 — SELECT만 (저장·합계 불변). 계산 = analysis_route_calc.
범위 = 분석 시작일 ~ 비용 배분 저장 마지막 날 (그리드 뷰와 같음). day = 그날 실제 도로 경로 (route_legs.path)."""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

from app.services import analysis_calc as ac
from app.services import analysis_route_calc as rc
from app.services import dash_db
from app.services.manager_service import today

logger = logging.getLogger(__name__)

SQL_COST = """SELECT work_date, manager_name, cost_total, extras, labor, labor_est, ot_expected, incentive, vehicle, fuel, fuel_est FROM fact_cost_day
WHERE manager_key = :m AND work_date BETWEEN :a AND :b"""
SQL_STOPS = """SELECT work_date, stop_key, address_id, address_name, net_revenue, cancelled FROM fact_stop_day
WHERE manager_id = :m AND work_date BETWEEN :a AND :b AND NOT is_internal"""
SQL_LEGS = """SELECT route_date, seq, to_lat, to_lng, distance_m, status, to_stop_ids FROM route_legs
WHERE manager_id = :m AND route_date BETWEEN :a AND :b ORDER BY route_date, seq"""
SQL_PATH = """SELECT seq, path, to_stop_ids, to_lat, to_lng, status FROM route_legs
WHERE manager_id = :m AND route_date = :d ORDER BY seq"""
SQL_DSTOPS = """SELECT stop_key, address_id, address_name, lat, lng, meal, net_revenue FROM fact_stop_day
WHERE manager_id = :m AND work_date = :d AND NOT cancelled AND NOT is_internal"""


def _range(frm: date, to: date):
    from app.services import analysis_service as an
    last = an.saved_to()   # 못 읽으면 None
    if isinstance(last, datetime):
        last = last.date()
    hi = min(to, last or (today() - timedelta(days=1)))
    lo = max(frm, ac.ANALYSIS_FROM)
    if lo > hi:
        raise ValueError(f"분석 범위({ac.ANALYSIS_FROM.isoformat()} ~ {hi.isoformat()})와 겹치지 않습니다")
    return lo, hi


def _path(v) -> list:
    """route_legs.path = NAVER [경도, 위도] 목록 → [[위도, 경도]]"""
    if v is None:
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    return [[round(float(q[1]), 5), round(float(q[0]), 5)] for q in v if isinstance(q, (list, tuple)) and len(q) >= 2]


def route_view(frm: date, to: date, manager: int, day: date | None = None) -> dict:
    a, b = _range(frm, to)
    p = {"m": int(manager), "a": a, "b": b}
    cost = dash_db.rows(SQL_COST, p)
    out = rc.build(cost, dash_db.rows(SQL_STOPS, p), dash_db.rows(SQL_LEGS, p))
    name = next((r["manager_name"] for r in cost if r.get("manager_name")), None)
    try:
        from app.services import route_leg_service as rls
        o = rls._origin()
        origin = {"lat": float(o["lat"]), "lng": float(o["lng"])}
    except Exception:  # noqa: BLE001
        logger.exception("출발지 좌표 조회 실패")
        origin = None
    detail = None
    if day is not None:
        ds = day.isoformat()
        dd = next((d for d in out["days"] if d["date"] == ds), None)
        if dd is None:
            raise ValueError(f"{ds}은(는) 이 노선의 분석 범위 운행일이 아닙니다")
        q = {"m": int(manager), "d": day}
        path, order = [], {}
        for i, lg in enumerate(dash_db.rows(SQL_PATH, q)):
            seg = _path(lg.get("path"))
            if not seg and lg.get("to_lat") is not None and lg.get("status") != "unreachable":
                seg = [[round(float(lg["to_lat"]), 5), round(float(lg["to_lng"]), 5)]]
            path.extend(seg)
            for k in lg.get("to_stop_ids") or []:
                order.setdefault(str(k), i + 1)
        rare = {r["address_id"]: r.get("visits") for r in dd["rare"]}
        stops = []
        for s in dash_db.rows(SQL_DSTOPS, q):
            stops.append({"order": order.get(str(s["stop_key"])), "stop_key": str(s["stop_key"]),
                          "address_id": s.get("address_id"), "name": s.get("address_name"),
                          "lat": float(s["lat"]) if s.get("lat") is not None else None,
                          "lng": float(s["lng"]) if s.get("lng") is not None else None,
                          "meal": s.get("meal"), "rev": int(s.get("net_revenue") or 0),
                          "rare": s.get("address_id") in rare, "visits": rare.get(s.get("address_id"))})
        stops.sort(key=lambda s: (s["order"] is None, s["order"] or 0))
        detail = {"date": ds, "path": path, "stops": stops}
    return {"manager": int(manager), "name": name, "from": a.isoformat(), "to": b.isoformat(),
            "origin": origin, **out, "detail": detail}
# END analysis_route.py
