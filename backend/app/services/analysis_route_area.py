"""[P8-b-2j-8] 노선 영역 조회 — route_legs SELECT만 (금액·저장 무관). 계산 = analysis_route_area_calc.
결과 재사용: (기간, 구간 수, 마지막 id, 출발지) 같으면 TTL초 동안 메모리 재사용 — 저장 구간은 다시 계산하지 않음 (024_route_legs).
[P8-b-2j-9] support(대신·임시 운행 노선 키, 쉼표) = 색·이름표 순서만 바꿈 → 영역 칸은 재사용하고 마무리(finish)만 다시 계산."""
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
SUPPORT_MAX = 50
SUPPORT_KEEP = 4   # [P8-b-2j-9] 같은 영역에서 support 조합별 응답 보관 수
_cache: dict = {}   # key → [시각, 영역(areas 결과), 기본 meta, {support: 응답}]
_lock = threading.Lock()


def _keys(s) -> tuple:
    """[P8-b-2j-9] '12,25' → (12, 25). 숫자 아닌 값 = ValueError (guard → 400)."""
    if not s:
        return ()
    out = set()
    for x in str(s).split(","):
        x = x.strip()
        if not x:
            continue
        if not x.isdigit():
            raise ValueError("support 값이 올바르지 않습니다 (노선 번호를 쉼표로 구분)")
        out.add(int(x))
    if len(out) > SUPPORT_MAX:
        raise ValueError(f"support는 {SUPPORT_MAX}개 이내로 지정하세요")
    return tuple(sorted(out))


def route_areas(a: date, b: date, olat=None, olng=None, support=None) -> dict:
    if b < a:
        raise ValueError("기간이 올바르지 않습니다")
    if (b - a).days > 400:
        raise ValueError("노선 영역은 400일 이내로 조회하세요")
    sup = _keys(support)
    ver = dash_db.rows(SQL_VER, {"a": a, "b": b})[0]
    origin = (float(olat), float(olng)) if olat is not None and olng is not None else None
    key = (a, b, int(ver["n"] or 0), int(ver["mx"] or 0), origin)
    now = time.time()
    ar = base = None
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < TTL:
            if sup in hit[3]:
                return hit[3][sup]
            ar, base = hit[1], hit[2]
    if ar is None:
        t0 = time.time()
        legs = dash_db.rows(SQL_LEGS, {"a": a, "b": b})
        t1 = time.time()
        n_legs = len(legs)
        by, days, dep = ac.day_cells(legs, origin)
        del legs   # [P8-b-2j-9] 경로 본문(약 160만 점)을 계산 중 들고 있지 않음
        ar = ac.areas(by, days)
        del by
        base = {"from": str(a), "to": str(b), "legs": n_legs, "dep_legs": dep, "origin": origin is not None,
                "share": ac.SHARE, "min_days": ac.MIN_DAYS, "grow_m": ac.GROW_M, "shrink_m": ac.SHRINK_M,
                "simplify_m": ac.SIMPLIFY_M, "hole_fill": ac.HOLE_FILL,
                "read_s": round(t1 - t0, 2), "calc_s": round(time.time() - t1, 2)}
    t2 = time.time()
    rows = ac.finish(ar, sup)
    out = {"meta": {**base, "support": list(sup), "finish_s": round(time.time() - t2, 2)}, "routes": rows}
    with _lock:
        ent = _cache.get(key)
        if ent is None or now - ent[0] >= TTL:
            _cache.pop(key, None)
            while len(_cache) >= KEEP:
                _cache.pop(next(iter(_cache)))
            ent = [now, ar, base, {}]
            _cache[key] = ent
        if len(ent[3]) >= SUPPORT_KEEP:
            ent[3].clear()
        ent[3][sup] = out
    logger.info("route areas %s~%s 노선 %d support %s 읽기 %ss 계산 %ss 마무리 %ss", a, b, len(rows), list(sup),
                base["read_s"], base["calc_s"], out["meta"]["finish_s"])
    return out
# END analysis_route_area.py
