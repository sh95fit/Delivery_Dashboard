"""[P8-0b-2e] 매일 스냅샷 작업 일정 — 순수 함수 (DB 없음, 단위 테스트 대상)."""
from __future__ import annotations

from datetime import date, timedelta


def prev_month_first(d: date) -> date:
    return (d.replace(day=1) - timedelta(days=1)).replace(day=1)


def due(hour: int, run_hour: int, last_run, saved_on, today: date) -> bool:
    """run_hour 이후 · 이 프로세스에서 오늘 안 돌았음 · 이번 달 물류비가 오늘 저장 안 됨."""
    if hour < run_hour or last_run == today:
        return False
    return saved_on is None or saved_on < today


def alloc_targets(rows, version: str, since: date) -> list:
    """배분 다시 저장할 달 = 배분 버전이 다름 · 배분 없음 · 비용이 배분보다 나중에 저장됨."""
    out = []
    for r in rows:
        m = r["month"]
        if m < since:
            continue
        a, s = r.get("alloc_saved_at"), r.get("saved_at")
        rv = r.get("rev_saved_at")   # [P8-0c-3] 그 달 매출 스냅샷 마지막 저장
        if (r.get("alloc_version") != version or a is None or (s is not None and a < s)
                or (rv is not None and a < rv)):
            out.append(m)
    return sorted(out)


def stale_days(have, src: dict, saved: dict) -> list:
    """[P8-0c-3] 저장된 날 중 운영 DB 주문 합계(판매−환불) ≠ 저장된 상품 행 합계. 최근 날짜부터."""
    return sorted((d for d in have if int(src.get(d) or 0) != int(saved.get(d) or 0)), reverse=True)
