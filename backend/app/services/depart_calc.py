"""[P8-0b-3] 회차 첫 출발 시각 역산 (순수 함수, DB 없음).

출발 = 첫 배송지 완료 - 출발지->첫 배송지 NAVER 운전 시간 (route_legs 첫 구간).
첫 구간이 출발지에서 시작하지 않으면(11/29 이전 석식 등) 역산하지 않는다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

ORIGIN_TOL = 0.0001      # 약 10m (route_return_calc와 같은 기준)


def _dt(v):
    if v is None:
        return None
    return datetime.fromisoformat(v) if isinstance(v, str) else v


def depart(first: dict | None, origin: dict) -> dict | None:
    """first = 그 회차 첫 route_legs 행. 반환 None = 아직 완료 없음."""
    if not first:
        return None
    done = _dt(first.get("delivered_at"))
    if done is None:
        return None
    base = {"at": None, "first_done": done.isoformat(), "drive_min": 0.0}
    try:
        from_origin = (abs(float(first["from_lat"]) - origin["lat"]) < ORIGIN_TOL
                       and abs(float(first["from_lng"]) - origin["lng"]) < ORIGIN_TOL)
    except (KeyError, TypeError, ValueError):
        from_origin = False
    if not from_origin:
        return {**base, "basis": "not_origin"}
    st = first.get("status")
    if st == "unreachable":
        return {**base, "basis": "unreachable"}
    drive = int(first.get("duration_ms") or 0) if st == "ok" else 0
    return {**base, "at": (done - timedelta(milliseconds=drive)).isoformat(),
            "drive_min": round(drive / 60000, 1), "basis": "ok" if st == "ok" else "same"}


def earliest(items: list) -> dict | None:
    """회차 중 가장 이른 출발 (역산된 것 우선, 없으면 첫 항목 그대로)."""
    ok = [x for x in items if x and x.get("at")]
    if ok:
        return min(ok, key=lambda x: _dt(x["at"]))
    rest = [x for x in items if x]
    return rest[0] if rest else None
