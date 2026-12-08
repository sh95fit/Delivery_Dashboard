"""[P7-1f] 환불 사유 — 최근 FRESH_DAYS일은 원본에서 바로 읽기 (DB 없음)."""
from datetime import date, datetime

from app.services import revenue_facts_service as rfs
from app.services.day_aggregate import KST


def test_range_sql_keeps_same_conditions():
    s = rfs.SQL_REFUNDS_RANGE
    assert "o.delivery_date AS work_date" in s and "BETWEEN :a AND :b" in s and "= :d" not in s
    for cond in ("od.deleted_at IS NULL", "od.is_refund = 1", "od.product_id IN :lineups", "o.deleted_at IS NULL"):
        assert cond in s


def test_recent_window_reads_last_days_from_source(monkeypatch):
    saved = [{"work_date": date(2026, 11, 20), "detail_id": 1}, {"work_date": date(2026, 12, 1), "detail_id": 2}]
    calls = []
    monkeypatch.setattr(rfs, "refund_fact_rows", lambda a, b: saved)
    monkeypatch.setattr(rfs, "fresh_refund_rows",
                        lambda a, b: calls.append((a, b)) or [{"work_date": date(2026, 12, 8), "detail_id": 3}])
    rows, fresh = rfs.recent_refund_rows(date(2026, 11, 1), date(2026, 12, 8), datetime(2026, 12, 8, 10, tzinfo=KST))
    assert calls == [(date(2026, 11, 29), date(2026, 12, 8))]
    assert [r["detail_id"] for r in rows] == [1, 3]          # 11/29 이후 저장분(2)은 원본으로 대체
    assert fresh[0] == "2026-11-29" and fresh[-1] == "2026-12-08" and len(fresh) == rfs.FRESH_DAYS


def test_old_range_uses_saved_only(monkeypatch):
    def boom(a, b):
        raise AssertionError("오래된 기간은 원본 조회 금지")
    monkeypatch.setattr(rfs, "refund_fact_rows", lambda a, b: [{"work_date": date(2026, 9, 1), "detail_id": 9}])
    monkeypatch.setattr(rfs, "fresh_refund_rows", boom)
    rows, fresh = rfs.recent_refund_rows(date(2026, 9, 1), date(2026, 9, 30), datetime(2026, 12, 8, tzinfo=KST))
    assert fresh == [] and len(rows) == 1
