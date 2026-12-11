"""[P8-0b-1] 복귀 구간 — 순수 함수 (DB 없음, 단위 테스트 대상).

회차 마지막 구간 = 같은 날·같은 계정에 다음 구간이 없거나, 다음 구간이 출발지에서 시작
(route_leg_service는 중식·석식 첫 구간을 출발지 좌표에서 시작한다).
"""
from __future__ import annotations

ORIGIN_TOL = 0.0001      # 약 10m — 출발지에서 시작한 구간 판정


def point_key(lat, lng) -> str:
    """좌표 소수 4자리(약 10m) — 같은 지점의 복귀 경로는 한 번만 계산."""
    return f"{round(float(lat), 4):.4f},{round(float(lng), 4):.4f}"


def at_origin(lat, lng, origin: dict) -> bool:
    return abs(float(lat) - origin["lat"]) < ORIGIN_TOL and abs(float(lng) - origin["lng"]) < ORIGIN_TOL


def block_ends(legs: list[dict], origin: dict) -> list[dict]:
    """legs = route_legs 행 (route_date, manager_id, seq 순). 회차마다 마지막 구간의 도착 지점."""
    out = []
    for i, leg in enumerate(legs):
        nx = legs[i + 1] if i + 1 < len(legs) else None
        same = nx is not None and nx["route_date"] == leg["route_date"] and nx["manager_id"] == leg["manager_id"]
        if same and not at_origin(nx["from_lat"], nx["from_lng"], origin):
            continue
        out.append({"route_date": leg["route_date"], "manager_id": int(leg["manager_id"]), "seq": int(leg["seq"]),
                    "lat": float(leg["to_lat"]), "lng": float(leg["to_lng"]),
                    "key": point_key(leg["to_lat"], leg["to_lng"])})
    return out
