"""[P8-0b-8] 물류비 순매출 = 매출 관리와 같은 원천 (순수 함수, DB 없음).

매출 관리(sales_service.load) = 배송 기록 있는 날 배송 건 금액을 판매된 모든 상품 행(fact_sale_line) 합으로,
배송 건에 안 붙는 상품 행은 '노선 미연결' 건으로 더함. 하루 집계(day_aggregate)는 주력 라인업·배송 건 연결분만 셈.
→ 물류비 화면도 오늘까지는 매출 관리 배송 건을 (날짜, 계정)으로 묶어 씀. 노선 미연결 = 계정 없음(None).
"""
from __future__ import annotations

from datetime import date


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def by_day_manager(stops, skip_days=()) -> dict:
    """배송 건 → {날짜: {계정: {net_revenue, cancel_loss, unlinked}}}. skip_days(저장 대기·실패)는 뺌 → 호출 쪽이 기존 값 사용."""
    skip = {_d(x) for x in skip_days}
    out: dict = {}
    for s in stops:
        d = _d(s["work_date"])
        if d in skip:
            continue
        mid = None if s.get("unlinked") or s.get("manager_id") is None else int(s["manager_id"])
        b = out.setdefault(d, {}).setdefault(mid, {"net_revenue": 0, "cancel_loss": 0, "unlinked": 0})
        net = int(s.get("net_revenue") or 0)
        b["net_revenue"] += net
        b["cancel_loss"] += int(s.get("cancel_loss") or 0)
        if s.get("unlinked"):
            b["unlinked"] += net
    return out


def usable(failed) -> bool:
    """날짜 없는 실패(전체 조회·상품 행 조회 실패)가 있으면 매출 관리 값을 쓰지 않음."""
    return not any(f.get("date") is None for f in failed or [])
# END revenue_merge_calc
