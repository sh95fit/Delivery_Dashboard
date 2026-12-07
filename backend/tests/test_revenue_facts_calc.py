"""P7-0 매출 분석 스냅샷 순수 함수."""
from datetime import date, datetime, timedelta

from app.services import revenue_facts_calc as calc
from app.services.day_aggregate import KST

RULES = calc.compile_rules(calc.DEFAULT_RULES)

# 2026-08-01 이후 환불 memo 실제 분포 (memo, 건수)
MEMOS = [
    ("이물질", 31), ("누락", 25), ("배송지연", 20), ("16일변질의심(할인적용)", 11), ("가정식변질문의(찬)", 4),
    ("변질문의건", 3), ("밥 누락", 3), ("배송지연(30분이상 전액환불)", 3), ("반찬 변질", 3), ("배송지연(취소)", 2),
    ("잼 누락", 2), ("취소", 2), ("10/30 변질건-식사보상", 2), ("반찬 누락", 2), ("배송취소", 2),
    ("물봉지 터짐", 2), ("18일 이물질(할인적용)", 2), ("밥 2개 누락", 1), ("배송누락", 1), ("석식-찬용기파손", 1),
    ("가정식(찬) 누락", 1), ("체험대신 10개 차감혜택.", 1), ("수거할 때, 안먹은 도시락 수거했다고함.", 1),
    ("타회사 주문건", 1), ("과일 1종 누락", 1), ("빵 누락", 1), ("소통 미스로 오주문 및 배송되어 반품처리.", 1),
    ("수량 누락", 1), ("식감 관련 voc접수, 1개 반품처리", 1), ("변질", 1), ("변질(크림치즈)", 1), ("이물문의건", 1),
    ("주문 오수정", 1), ("전구성누락", 1), ("소스", 1), ("변질문의건(가정식찬)", 1), ("고기 덜익음", 1),
    ("배송 누락", 1), ("밥 이물질", 1), ("배송 지연", 1), ("누락(가정식찬)", 1), ("용기파손", 1), ("소스 누락", 1),
    ("밥+메인 누락", 1), ("메인반찬 누락", 1), ("체험단(앱주문실수건)", 1), ("식사 쏟아짐", 1),
]


def test_region_of():
    assert calc.region_of("서울 강남구 테헤란로 1") == ("서울", "강남구")
    assert calc.region_of("서울특별시 서초구 반포대로 2") == ("서울", "서초구")
    assert calc.region_of("경기 성남시 분당구 판교로 3") == ("경기", "성남시")
    assert calc.region_of("테헤란로 1") == (None, None)
    assert calc.region_of("") == (None, None)
    assert calc.region_of(None) == (None, None)


def test_classify_real_memos_all_classified():
    counts: dict[str, int] = {}
    for memo, n in MEMOS:
        major, minor = calc.classify(memo, RULES)
        assert minor != "미분류", memo
        counts[minor] = counts.get(minor, 0) + n
    assert counts == {
        "배송지연": 26, "배송 누락": 3, "파손·쏟아짐": 5, "수거 문제": 1,
        "이물": 35, "변질": 26, "조리·식감": 2, "구성 누락": 42,
        "주문 오류": 4, "혜택·차감": 1, "취소": 4,
    }
    assert sum(counts.values()) == 149


def test_classify_priority_and_empty():
    assert calc.classify("배송지연(취소)", RULES) == ("배송", "배송지연")     # 지연이 취소보다 먼저
    assert calc.classify("밥 이물질", RULES) == ("품질", "이물")              # 이물이 누락보다 먼저
    assert calc.classify("", RULES) == calc.UNCLASSIFIED
    assert calc.classify("알 수 없음", RULES) == calc.UNCLASSIFIED


def test_bad_rule_is_skipped():
    rules = calc.compile_rules([{"priority": 1, "pattern": "(", "major": "x", "minor": "x"},
                                {"priority": 2, "pattern": "지연", "major": "배송", "minor": "배송지연"}])
    assert calc.classify("배송지연", rules) == ("배송", "배송지연")


def test_comp_tags_and_incident():
    assert calc.comp_tags("16일변질의심(할인적용)") == ["할인"]
    assert calc.comp_tags("배송지연(30분이상 전액환불)") == ["전액환불"]
    assert calc.incident_key("16일변질의심(할인적용)") == "16일"
    assert calc.incident_key("10/30 변질건-식사보상") == "10/30"
    assert calc.incident_key("이물질") is None


def test_stop_rows_sum_equals_totals():
    agg = {"stops": [
        {"delivery_id": "a", "address_id": 1, "meal": "lunch", "manager_id": 7, "meals": 10, "gross_revenue": 80000,
         "refund_amount": 8000, "net_revenue": 72000, "delivered_at": "x", "lineups": {"4": {"qty": 10}}},
        {"delivery_id": "b", "address_id": 2, "meal": "dinner", "manager_id": 8, "meals": 3, "gross_revenue": 24000,
         "refund_amount": 0, "net_revenue": 24000, "delivered_at": None},
    ]}
    meta = {1: {"account_id": 11, "street_address": "서울 강남구 테헤란로 1"}}
    rows = calc.stop_rows(agg, meta)
    assert [r["stop_key"] for r in rows] == ["a", "b"]
    assert rows[0]["account_id"] == 11 and rows[0]["gu"] == "강남구" and rows[0]["delivered"] is True
    assert rows[1]["account_id"] is None and rows[1]["gu"] is None and rows[1]["delivered"] is False
    assert sum(r["net_revenue"] for r in rows) == 96000


def test_refund_rows_and_diff():
    raw = [
        {"detail_id": 1, "order_id": 1, "account_id": 11, "address_id": 1, "product_id": 4, "qty": 1, "amount": 8800, "memo": " 이물질 "},
        {"detail_id": 2, "order_id": 2, "account_id": 99, "address_id": 5, "product_id": 4, "qty": 1, "amount": 8800, "memo": "누락"},
    ]
    rows = calc.refund_rows(raw, {"address_ids": set(), "account_ids": {99}})
    assert rows[0]["amount_ex"] == 8000 and rows[0]["memo"] == "이물질" and rows[0]["is_internal"] is False
    assert rows[1]["is_internal"] is True                                   # 직원식은 비교에서 제외
    assert calc.refund_diff(rows, {"refund_amount": 8000, "cancel_refund": 0}) == 0
    assert calc.refund_diff(rows, {"refund_amount": 7999}) == 1
    assert calc.diff_ok(1, 2) and not calc.diff_ok(5000, 2)


def test_summarize_refunds():
    rows = [{"memo": "이물질", "qty": 2, "amount_vat": 17600, "amount_ex": 16000},
            {"memo": "배송지연", "qty": 1, "amount_vat": 8800, "amount_ex": 8000},
            {"memo": "이물문의건", "qty": 1, "amount_vat": 8800, "amount_ex": 8000}]
    s = calc.summarize_refunds(rows, RULES)
    assert s["이물"] == {"major": "품질", "n": 2, "qty": 3, "amount_vat": 26400, "amount_ex": 24000}
    assert s["배송지연"]["n"] == 1


def test_needs_save():
    today = date(2026, 12, 4)
    old_save = datetime(2026, 12, 3, 23, 0, tzinfo=KST)
    now_save = datetime(2026, 12, 4, 1, 0, tzinfo=KST)
    assert calc.needs_save(date(2026, 12, 1), None, today, "v8", 35)
    assert calc.needs_save(date(2026, 12, 1), {"cache_version": "v7", "saved_at": now_save}, today, "v8", 35)
    assert calc.needs_save(date(2026, 12, 1), {"cache_version": "v8", "saved_at": old_save}, today, "v8", 35)
    assert not calc.needs_save(date(2026, 12, 1), {"cache_version": "v8", "saved_at": now_save}, today, "v8", 35)
    far = today - timedelta(days=60)                                         # 35일보다 지난 날은 다시 저장 안 함
    assert not calc.needs_save(far, {"cache_version": "v8", "saved_at": old_save}, today, "v8", 35)
