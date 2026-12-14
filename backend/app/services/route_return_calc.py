"""[P8-0b-1] 복귀 구간 — 순수 함수 (DB 없음, 단위 테스트 대상).

회차 마지막 구간 = 같은 날·같은 계정에 다음 구간이 없거나, 다음 구간이 새 회차를 시작
(route_leg_service는 중식·석식 첫 구간을 출발지 좌표에서 시작한다).
[P8-0b-2d] 2026-11-29 이전은 석식 첫 구간이 중식 마지막 배송지에서 이어져 있다 →
완료 간격 120분 이상 + 다음 완료 14시(KST) 이후면 새 회차 (석식 추정 분리).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

ORIGIN_TOL = 0.0001      # 약 10m — 출발지에서 시작한 구간 판정
KST = timezone(timedelta(hours=9))
LEGACY_SPLIT_UNTIL = date(2026, 11, 29)
LEGACY_GAP_MS = 120 * 60_000
LEGACY_FROM_HOUR = 14


def point_key(lat, lng) -> str:
    """좌표 소수 4자리(약 10m) — 같은 지점의 복귀 경로는 한 번만 계산."""
    return f"{round(float(lat), 4):.4f},{round(float(lng), 4):.4f}"


def at_origin(lat, lng, origin: dict) -> bool:
    return abs(float(lat) - origin["lat"]) < ORIGIN_TOL and abs(float(lng) - origin["lng"]) < ORIGIN_TOL


def _dt(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = datetime.fromisoformat(v)
    if v.tzinfo is None:
        v = v.replace(tzinfo=KST)
    return v


def legacy_split(prev: dict, leg: dict, d) -> bool:
    """출발지가 아닌 곳에서 이어진 석식 회차 (2026-11-29 이전만)."""
    if d is None or d > LEGACY_SPLIT_UNTIL:
        return False
    a, b = _dt(prev.get("delivered_at")), _dt(leg.get("delivered_at"))
    if a is None or b is None:
        return False
    return (b - a).total_seconds() * 1000 >= LEGACY_GAP_MS and b.astimezone(KST).hour >= LEGACY_FROM_HOUR


def new_block(prev, leg: dict, origin: dict, d) -> bool:
    if prev is None:
        return True
    return at_origin(leg["from_lat"], leg["from_lng"], origin) or legacy_split(prev, leg, d)


def _point(leg: dict) -> dict:
    return {"route_date": leg["route_date"], "manager_id": int(leg["manager_id"]), "seq": int(leg["seq"]),
            "lat": float(leg["to_lat"]), "lng": float(leg["to_lng"]), "key": point_key(leg["to_lat"], leg["to_lng"])}


def block_ends(legs: list[dict], origin: dict) -> list[dict]:
    """legs = route_legs 행 (route_date, manager_id, seq 순). 회차마다 마지막 구간의 도착 지점."""
    out = []
    for i, leg in enumerate(legs):
        nx = legs[i + 1] if i + 1 < len(legs) else None
        same = nx is not None and nx["route_date"] == leg["route_date"] and nx["manager_id"] == leg["manager_id"]
        if same and not new_block(leg, nx, origin, nx["route_date"]):
            continue
        out.append(_point(leg))
    return out


def legacy_starts(legs: list[dict], origin: dict) -> list[dict]:
    """석식 추정 분리 회차의 첫 도착 지점 — 출발지→첫 지점은 이 지점 복귀 경로를 역방향 근사로 쓴다."""
    out = []
    for i in range(1, len(legs)):
        pv, leg = legs[i - 1], legs[i]
        if pv["route_date"] != leg["route_date"] or pv["manager_id"] != leg["manager_id"]:
            continue
        if at_origin(leg["from_lat"], leg["from_lng"], origin):
            continue
        if legacy_split(pv, leg, leg["route_date"]):
            out.append(_point(leg))
    return out
