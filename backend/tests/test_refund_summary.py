"""[P7-1e] 환불 사유 집계 — 차트용 일자별 묶음 (DB 없음)."""
from datetime import date

from app.services import revenue_facts_calc as calc


def _r(d, memo, cat, major, kind, qty=1, amt=8800):
    return {"work_date": d, "memo": memo, "category": cat, "major": major, "kind": kind, "qty": qty, "amount_vat": amt}


def test_daily_cells_merge_same_day_memo_and_class():
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    rows = [
        _r(d1, "배송 지연", "배송지연", "배송", "auto", 2, 17600),
        _r(d1, "배송지연!", "배송지연", "배송", "auto", 1, 8800),   # 띄어쓰기·기호만 다름 → 같은 묶음
        _r(d1, "배송지연", "이물질", "품질", "row"),               # 같은 메모라도 건별 지정은 따로
        _r(d2, "", "미분류", "미분류", "none"),
    ]
    out = calc.daily_cells(rows)
    assert len(out) == 3
    auto = next(c for c in out if c["kind"] == "auto")
    assert auto == {"date": "2026-12-01", "memo_norm": "배송지연", "category": "배송지연", "major": "배송",
                    "kind": "auto", "n": 2, "qty": 3, "amount_vat": 26400}
    assert [c["date"] for c in out] == ["2026-12-01", "2026-12-01", "2026-12-02"]
    assert sum(c["n"] for c in out) == len(rows)
    assert sum(c["amount_vat"] for c in out) == sum(r["amount_vat"] for r in rows)
