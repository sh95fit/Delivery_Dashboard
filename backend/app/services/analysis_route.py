"""[P8-b-2d · P8-b-2e · P8-b-2f] 노선 일자별 경로·비용 순위 조회 — SELECT만 (저장·합계 불변). 계산 = analysis_route_calc.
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
# [P8-b-2j-1] 순위 보기 = path 본문 대신 형식·점 수만 (염슬기 9~11월 2,228구간 path 2.1MB 읽기 0.28s → 0.02s)
SQL_LEGS_FULL = """SELECT route_date, seq, to_lat, to_lng, distance_m, status, to_stop_ids, path FROM route_legs
WHERE manager_id = :m AND route_date BETWEEN :a AND :b ORDER BY route_date, seq"""
SQL_LEGS = """SELECT route_date, seq, to_lat, to_lng, distance_m, status, to_stop_ids,
       jsonb_typeof(path) AS path_type,
       CASE WHEN jsonb_typeof(path) = 'array' THEN jsonb_array_length(path) ELSE 0 END AS path_n
FROM route_legs
WHERE manager_id = :m AND route_date BETWEEN :a AND :b ORDER BY route_date, seq"""
SQL_PATH = """SELECT seq, path, to_stop_ids, to_lat, to_lng, status FROM route_legs
WHERE manager_id = :m AND route_date = :d ORDER BY seq"""
SQL_DSTOPS = """SELECT work_date, stop_key, address_id, address_name, lat, lng, meal, net_revenue FROM fact_stop_day
WHERE manager_id = :m AND work_date = :d AND NOT cancelled AND NOT is_internal"""


# [P8-b-2g-3] 배송 건 순매출 = 판매된 모든 상품 (sales_calc.line_money: 직원식·취소 제외, 판매 − 환불)
SQL_LREV = """SELECT l.work_date, CAST(l.delivery_id AS TEXT) AS stop_key,
       SUM(CASE WHEN l.is_internal OR l.cancelled THEN 0 WHEN l.is_refund THEN -l.amount_ex ELSE l.amount_ex END) AS net
FROM fact_sale_line l
WHERE l.work_date BETWEEN :a AND :b AND l.delivery_id IS NOT NULL
  AND CAST(l.delivery_id AS TEXT) IN (SELECT CAST(s.stop_key AS TEXT) FROM fact_stop_day s
                                      WHERE s.manager_id = :m AND s.work_date BETWEEN :a AND :b)
GROUP BY l.work_date, l.delivery_id"""
SQL_LDAYS = "SELECT DISTINCT work_date FROM fact_sale_line WHERE work_date BETWEEN :a AND :b"


def _lines(p):
    """[P8-b-2g-3] 실패 시 저장값(fact_stop_day) 그대로 + rev_basis='saved' (화면 안내)."""
    try:
        return dash_db.rows(SQL_LREV, p), [r["work_date"] for r in dash_db.rows(SQL_LDAYS, p)], "lines"
    except Exception:  # noqa: BLE001
        logger.exception("노선 순매출(상품 행) 조회 실패 — 저장값 사용")
        return [], [], "saved"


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
    """route_legs.path → [[위도, 경도]] — [P8-b-2f] 형식 처리는 analysis_route_calc.road_path"""
    return rc.road_path(v)


def route_view(frm: date, to: date, manager: int, day: date | None = None) -> dict:
    a, b = _range(frm, to)
    p = {"m": int(manager), "a": a, "b": b}
    cost = dash_db.rows(SQL_COST, p)
    legs = dash_db.rows(SQL_LEGS, p)
    lrev, ldays, basis = _lines(p)   # [P8-b-2g-3] 분석·지도와 같은 순매출
    out = rc.build(cost, rc.apply_rev(dash_db.rows(SQL_STOPS, p), lrev, ldays), legs)
    name = next((r["manager_name"] for r in cost if r.get("manager_name")), None)
    try:
        from app.services import route_leg_service as rls
        o = rls._origin()
        origin = {"lat": float(o["lat"]), "lng": float(o["lng"])}
    except Exception:  # noqa: BLE001
        logger.exception("출발지 좌표 조회 실패")
        origin = None
    if all(lg.get("path_type") in rc.COV_TYPES for lg in legs):   # [P8-b-2j-1] 저장 구간 수만 (본문 없이)
        roads = rc.road_cov(legs)
    else:   # 배열 아닌 형식 있음 → 예전처럼 본문 읽어 판정
        roads = rc.roads(dash_db.rows(SQL_LEGS_FULL, p), origin)
    for d in out["days"]:
        r = roads.get(d["date"])
        if r:
            d["road_cov"] = {"n": r["n"], "road": r["road"], "same": r.get("same", 0)}   # [P8-b-2j-5]
    detail = None
    if day is not None:
        ds = day.isoformat()
        dd = next((d for d in out["days"] if d["date"] == ds), None)
        if dd is None:
            raise ValueError(f"{ds}은(는) 이 노선의 분석 범위 운행일이 아닙니다")
        q = {"m": int(manager), "d": day}
        legs_d = dash_db.rows(SQL_PATH, q)
        rd = rc.roads([{**lg, "route_date": ds} for lg in legs_d], origin).get(ds, {"segs": [], "n": 0, "road": 0})
        path = [pt for g in rd["segs"] for pt in g["path"]]
        order = {}
        for i, lg in enumerate(legs_d):
            for k in rc._ids(lg.get("to_stop_ids")):
                order.setdefault(str(k), i + 1)
        rare = {r["address_id"]: r.get("visits") for r in dd["rare"]}
        stops = []
        for s in rc.apply_rev(dash_db.rows(SQL_DSTOPS, q), lrev, ldays):
            stops.append({"order": order.get(str(s["stop_key"])), "stop_key": str(s["stop_key"]),
                          "address_id": s.get("address_id"), "name": s.get("address_name"),
                          "lat": float(s["lat"]) if s.get("lat") is not None else None,
                          "lng": float(s["lng"]) if s.get("lng") is not None else None,
                          "meal": s.get("meal"), "rev": int(s.get("net_revenue") or 0),
                          "rare": s.get("address_id") in rare, "visits": rare.get(s.get("address_id"))})
        stops.sort(key=lambda s: (s["order"] is None, s["order"] or 0))
        detail = {"date": ds, "path": path, "stops": stops, "segs": rd["segs"], "cov": {"n": rd["n"], "road": rd["road"], "same": rd.get("same", 0)}}
    return {"manager": int(manager), "name": name, "from": a.isoformat(), "to": b.isoformat(),
            "origin": origin, **out, "detail": detail, "rev_basis": basis}
def route_paths(frm: date, to: date, manager: int, days: str) -> dict:
    """[P8-b-2i] 선택 일자(쉼표 구분, 최대 rc.PATHS_MAX일) 저장 도로 경로 — 구간별 (road = 저장 경로 / 아니면 직선), 단순화 rc.SIMPLIFY_M."""
    a, b = _range(frm, to)
    try:
        ds = sorted({date.fromisoformat(x.strip()) for x in str(days).split(",") if x.strip()})
    except ValueError:
        raise ValueError("날짜 형식은 YYYY-MM-DD입니다") from None
    if len(ds) > rc.PATHS_MAX:
        raise ValueError(f"한 번에 {rc.PATHS_MAX}일까지 그릴 수 있습니다")
    try:
        from app.services import route_leg_service as rls
        o = rls._origin()
        origin = {"lat": float(o["lat"]), "lng": float(o["lng"])}
    except Exception:  # noqa: BLE001
        logger.exception("출발지 좌표 조회 실패")
        origin = None
    out = {}
    for d in ds:
        if not (a <= d <= b):
            continue
        ks = d.isoformat()
        legs = dash_db.rows(SQL_PATH, {"m": int(manager), "d": d})
        r = rc.roads([{**lg, "route_date": ks} for lg in legs], origin).get(ks)
        if r:
            out[ks] = {"segs": [{"road": g["road"], "path": rc.simplify(g["path"])} for g in r["segs"]],
                       "cov": {"n": r["n"], "road": r["road"], "same": r.get("same", 0)}}
    return {"manager": int(manager), "paths": out}
# END analysis_route.py
