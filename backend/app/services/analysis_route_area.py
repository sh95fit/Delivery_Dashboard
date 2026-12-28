"""[P8-b-2j-8] 노선 영역 조회 — route_legs SELECT만 (금액·저장 무관). 계산 = analysis_route_area_calc.
결과 재사용: (기간, 구간 수, 마지막 id, 출발지) 같으면 TTL초 동안 메모리 재사용 — 저장 구간은 다시 계산하지 않음 (024_route_legs)."""
from __future__ import annotations

import logging
import threading
import time
from datetime import date

from app.services import analysis_route_area_calc as ac
from app.services import dash_db

logger = logging.getLogger(__name__)

SQL_VER = "SELECT count(*) AS n, COALESCE(max(id), 0) AS mx FROM route_legs WHERE route_date BETWEEN :a AND :b"
SQL_LEGS = """SELECT manager_id, route_date, from_lat, from_lng, path FROM route_legs
WHERE route_date BETWEEN :a AND :b AND manager_id IS NOT NULL
  AND jsonb_typeof(path) = 'array' AND jsonb_array_length(path) >= 2"""
TTL = 1800
KEEP = 6
_cache: dict = {}
_lock = threading.Lock()


def route_areas(a: date, b: date, olat=None, olng=None) -> dict:
    if b < a:
        raise ValueError("기간이 올바르지 않습니다")
    if (b - a).days > 400:
        raise ValueError("노선 영역은 400일 이내로 조회하세요")
    ver = dash_db.rows(SQL_VER, {"a": a, "b": b})[0]
    origin = (float(olat), float(olng)) if olat is not None and olng is not None else None
    key = (a, b, int(ver["n"] or 0), int(ver["mx"] or 0), origin)
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < TTL:
            return hit[1]
    t0 = time.time()
    legs = dash_db.rows(SQL_LEGS, {"a": a, "b": b})
    t1 = time.time()
    by, days, dep = ac.day_cells(legs, origin)
    rows = ac.finish(ac.areas(by, days))
    out = {"meta": {"from": str(a), "to": str(b), "legs": len(legs), "dep_legs": dep, "origin": origin is not None,
                    "share": ac.SHARE, "min_days": ac.MIN_DAYS, "grow_m": ac.GROW_M, "shrink_m": ac.SHRINK_M,
                    "read_s": round(t1 - t0, 2), "calc_s": round(time.time() - t1, 2)},
           "routes": rows}
    with _lock:
        while len(_cache) >= KEEP:
            _cache.pop(next(iter(_cache)))
        _cache[key] = (now, out)
    logger.info("route areas %s~%s 구간 %d 출발 %d 노선 %d 읽기 %.2fs 계산 %.2fs", a, b, len(legs), dep, len(rows), t1 - t0, time.time() - t1)
    return out
# END analysis_route_area.py
