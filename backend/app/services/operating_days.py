"""[P8-0b-5] 차량 운행일 판정 — 그날 그 차로 실제 운행(경로 또는 배송)한 계정.

- 운행 = route_legs 거리 > 0 또는 운영 DB 배송(delivery, 인센티브와 같은 조회)이 있는 (날짜, 계정)
- 달력(영업일·일요일·공휴일)은 보지 않음 → 일요일 특수 배송도 포함, 토요일에 안 다닌 차는 제외
- 차량 = Assign.vehicle (그날 계정 → 담당 인력 → 차량, 인센티브 담당 판정과 같은 결과)
- 쓰는 곳: 유류비 날짜 배분·유류비 화면 계정별(fuel_log_service), 물류비 차량비·유류비 계정 배분(logistics_service)
"""
from __future__ import annotations

import logging
from datetime import date

from app.services import dash_db
from app.services.assign_service import Assign
from app.services.fuel_log_calc import day_weights, group_operated, operated_dist

logger = logging.getLogger("operating_days")

SQL_ROUTE = """SELECT route_date, manager_id, SUM(distance_m) AS m FROM route_legs
    WHERE route_date BETWEEN :f AND :t AND manager_id IS NOT NULL
    GROUP BY route_date, manager_id HAVING SUM(distance_m) > 0"""


class Operated:
    """기간 f~t의 운행 (날짜, 계정) → {날짜: {차량: [계정, ...]}}."""

    def __init__(self, f: date, t: date, asg: Assign):
        self.dist: dict[tuple[date, int], int] = {}
        for r in dash_db.rows(SQL_ROUTE, {"f": f, "t": t}):
            self.dist[(r["route_date"], int(r["manager_id"]))] = int(r["m"] or 0)
        active = set(self.dist)
        self.stops_ok = True
        try:
            from app.services.incentive_service import fetch_stops_range   # 함수 안 import = 순환 import 방지
            for r in fetch_stops_range(f, t):
                if r.get("manager_id") is not None:
                    active.add((r["work_date"], int(r["manager_id"])))
        except Exception:  # noqa: BLE001
            self.stops_ok = False
            logger.exception("운행일 판정: 배송 조회 실패 — 경로 기록만으로 판정 %s~%s", f, t)
        self.active = active   # [P8-a-24] 운행한 (날짜, 계정) — 시급제 결근 추정 판정
        self.by_day, self.no_vehicle = group_operated(active, asg.vehicle)

    def users(self, d: date) -> dict[int, list[int]]:
        """그날 {차량: [실제 운행한 계정, ...]}"""
        return self.by_day.get(d, {})

    def weights(self) -> dict[int, dict[date, int]]:
        """차량별 날짜 가중치 (경로 거리 · 경로 없는 운행일 = 중앙값 · 경로 없는 차 = 운행일 균등)."""
        dist, used = operated_dist(self.by_day, self.dist)
        return day_weights(dist, used)
