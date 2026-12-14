"""[P8-0b-1] 복귀 구간 채우기 (회차 마지막 완료 지점 → 출발지, NAVER Directions 5).

- 원천 = route_legs (route_collector는 건드리지 않음). 회차 판정 = route_return_calc.block_ends
- 같은 지점(소수 4자리)은 한 번만 호출해 route_returns에 저장, 이후 재사용
- NAVER 호출 = route_leg_service._d5 (ROUTE_LEGS_MODE=live일 때만, naver_call_log purpose='returns')
  하루 한도에서 BACKFILL_RESERVE(500)회를 남기고 멈춤 → 당일 경로 우선
    python -m app.services.route_return_service 2026-09-01 2026-12-10
"""
from __future__ import annotations

import logging
import sys
from datetime import date, datetime, timedelta

from sqlalchemy import text

from app.database import get_dash_engine
from app.services import dash_db
from app.services import route_leg_service as rls
from app.services import route_return_calc as calc
from app.services.day_aggregate import KST

logger = logging.getLogger("route_returns")

SQL_LEGS = """SELECT route_date, manager_id, seq, from_lat, from_lng, to_lat, to_lng, delivered_at
FROM route_legs WHERE route_date BETWEEN :a AND :b ORDER BY route_date, manager_id, seq"""
SQL_HAVE = "SELECT from_key FROM route_returns WHERE origin_key = :o"
_INS = text("""INSERT INTO route_returns (from_key, origin_key, from_lat, from_lng, status, error_code, distance_m, duration_ms)
VALUES (:fk, :ok, :lat, :lng, :st, :code, :dist, :dur) ON CONFLICT (from_key, origin_key) DO NOTHING""")


def _room() -> bool:
    day, month = rls.calls_used(datetime.now(KST).date())
    return day < rls.DAILY_LIMIT - rls.BACKFILL_RESERVE and month < rls.MONTHLY_LIMIT


def fill(a: date, b: date) -> dict:
    origin = rls._origin()
    okey = calc.point_key(origin["lat"], origin["lng"])
    legs = list(dash_db.rows(SQL_LEGS, {"a": a, "b": b}))
    ends = calc.block_ends(legs, origin)
    starts = calc.legacy_starts(legs, origin)       # [P8-0b-2d] 석식 추정 분리 회차 첫 지점
    pts = ends + starts
    have = {r["from_key"] for r in dash_db.rows(SQL_HAVE, {"o": okey})}
    todo: dict[str, dict] = {}
    for e in pts:
        if e["key"] not in have:
            todo.setdefault(e["key"], e)
    out = {"from": a.isoformat(), "to": b.isoformat(), "routes": len(ends), "legacy_starts": len(starts),
           "points": len({e["key"] for e in pts}),
           "saved_before": len({e["key"] for e in pts} & have), "todo": len(todo),
           "ok": 0, "same": 0, "unreachable": 0, "retry": 0}
    for key, e in todo.items():
        if not _room():
            out["stopped"] = "하루 한도(지난 날짜 몫) 도달 — 내일 다시 실행"
            break
        try:
            code, route = rls._d5({"lat": e["lat"], "lng": e["lng"]}, [origin], {}, "returns")
        except rls.StopCalls as ex:
            out["stopped"] = str(ex)
            break
        except Exception:  # noqa: BLE001
            logger.exception("복귀 구간 %s 실패 — 다음 실행에 다시", key)
            out["retry"] += 1
            continue
        if code == 0 and route:
            s = route.get("summary") or {}
            st, dist, dur = "ok", int(s.get("distance") or 0), int(s.get("duration") or 0)
        elif code == 1:
            st, dist, dur = "same", 0, 0
        elif code in rls.UNREACHABLE:
            st, dist, dur = "unreachable", 0, 0
        else:
            logger.warning("복귀 구간 %s NAVER code %s — 다음 실행에 다시", key, code)
            out["retry"] += 1
            continue
        with get_dash_engine().begin() as c:
            c.execute(_INS, {"fk": key, "ok": okey, "lat": e["lat"], "lng": e["lng"], "st": st,
                             "code": None if st == "ok" else code, "dist": dist, "dur": dur})
        out[st] += 1
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    yesterday = datetime.now(KST).date() - timedelta(days=1)
    a = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 9, 1)
    b = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else yesterday
    print(fill(a, min(b, yesterday)))
