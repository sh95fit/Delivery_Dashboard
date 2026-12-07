"""P7-0 매출 분석 스냅샷 순수 함수 · [P7-0b] 환불 사유 카테고리-키워드."""
from datetime import date, datetime, timedelta
from pathlib import Path
import re

from app.services import revenue_facts_calc as calc
from app.services.day_aggregate import KST

TAX = calc.build_taxonomy(*calc.default_taxonomy_rows())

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


def name_of(memo):
    return calc.auto_classify(memo, TAX)["name"]


def test_region_of():
    assert calc.region_of("서울 강남구 테헤란로 1") == ("서울", "강남구")
    assert calc.region_of("서울특별시 서초구 반포대로 2") == ("서울", "서초구")
    assert calc.region_of("경기 성남시 분당구 판교로 3") == ("경기", "성남시")
    assert calc.region_of("테헤란로 1") == (None, None)
    assert calc.region_of("") == (None, None)
    assert calc.region_of(None) == (None, None)


def test_norm():
    assert calc.norm(" 배송 지연(취소) ") == "배송지연취소"
    assert calc.norm("VOC 접수!") == "voc접수"
    assert calc.norm(None) == ""


def test_real_memos_no_unclassified_no_multi():
    counts: dict[str, int] = {}
    for memo, n in MEMOS:
        r = calc.auto_classify(memo, TAX)
        assert r["kind"] == "auto", (memo, r)
        counts[r["name"]] = counts.get(r["name"], 0) + n
    assert counts == {
        "배송지연": 26, "배송 누락": 3, "파손·쏟아짐": 5, "수거 문제": 1,
        "이물질": 35, "변질": 26, "조리·식감": 2, "구성 누락": 42,
        "주문 오류": 4, "혜택·차감": 1, "취소": 4,
    }
    assert sum(counts.values()) == 149


def test_longer_keyword_wins_and_exclude():
    assert name_of("전구성누락") == "배송 누락"            # '누락'(구성)보다 '전구성누락'(배송)
    assert name_of("배송 누락") == "배송 누락"
    assert name_of("배송지연(취소)") == "배송지연"          # 취소는 '지연'이 있으면 제외
    assert name_of("배송취소") == "취소"


def test_exact_keyword():
    assert name_of("소스") == "구성 누락"
    assert name_of(" 소 스 ") == "구성 누락"               # 띄어쓰기 무시
    assert name_of("소스 변질") == "변질"                  # 일치 키워드는 메모 전체가 같을 때만


def test_multi_and_unclassified():
    r = calc.auto_classify("배송지연, 이물질", TAX)
    assert r["kind"] == "multi" and r["name"] == "복수사유" and r["candidates"] == ["배송지연", "이물질"]
    assert calc.auto_classify("기타 문의", TAX)["kind"] == "none"
    assert calc.auto_classify("", TAX)["name"] == "미분류"


def test_resolve_priority_row_memo_auto():
    cats, kws = calc.default_taxonomy_rows()
    ids = {c["name"]: c["id"] for c in cats}
    memo_over = {calc.norm("기타 문의"): ids["주문 오류"]}
    row_over = {7: ids["변질"]}
    assert calc.resolve(1, "기타 문의", TAX, memo_over, row_over)["kind"] == "memo"
    assert calc.resolve(1, "기타  문의!", TAX, memo_over, row_over)["name"] == "주문 오류"   # 같은 메모 묶음
    r = calc.resolve(7, "기타 문의", TAX, memo_over, row_over)
    assert r["kind"] == "row" and r["name"] == "변질"                                    # 건별이 우선
    assert calc.resolve(2, "이물질", TAX, memo_over, row_over)["kind"] == "auto"


def test_inactive_category_falls_back_to_auto():
    cats, kws = calc.default_taxonomy_rows()
    ids = {c["name"]: c["id"] for c in cats}
    for c in cats:
        if c["name"] == "주문 오류":
            c["active"] = False
    tax = calc.build_taxonomy(cats, kws)
    r = calc.resolve(1, "타회사 주문건", tax, {calc.norm("타회사 주문건"): ids["주문 오류"]}, {})
    assert r["kind"] == "none"


def test_summarize_and_memo_groups():
    raw = [(1, "이물질", 2, 17600), (2, "이물 질", 1, 8800), (3, "기타 문의", 1, 8800), (4, "배송지연, 이물질", 1, 8800)]
    rows = []
    for did, memo, qty, amt in raw:
        res = calc.resolve(did, memo, TAX, {}, {})
        rows.append({"detail_id": did, "memo": memo, "qty": qty, "amount_vat": amt, "amount_ex": amt * 10 // 11,
                     "category": res["name"], "major": res["major"], "kind": res["kind"], "candidates": res["candidates"]})
    s = calc.summarize(rows)
    assert s["이물질"]["n"] == 2 and s["이물질"]["qty"] == 3 and s["이물질"]["amount_vat"] == 26400
    assert s["미분류"]["n"] == 1 and s["복수사유"]["n"] == 1
    groups = calc.memo_groups(rows)
    assert [g["kind"] for g in groups] == ["none", "multi", "auto"]
    assert groups[2]["n"] == 2 and groups[2]["examples"] == ["이물질", "이물 질"]       # 띄어쓰기 달라도 한 묶음


def test_migration_seed_matches_default():
    sql = (Path(__file__).resolve().parents[1] / "migrations" / "048_refund_categories.sql").read_text(encoding="utf-8")
    for major, name, sort, contains, exact, exclude in calc.DEFAULT_TAXONOMY:
        assert f"('{major}', '{name}', {sort})" in sql, name
        for kind, words in (("contains", contains), ("exact", exact), ("exclude", exclude)):
            for w in words:
                assert f"('{name}', '{w}', '{kind}')" in sql, (name, w, kind)

    # [P7-0b] 반대 방향: SQL에만 있는 키워드도 잡는다 (키워드 줄 수 = 코드 키워드 수)
    n_code = sum(len(c) + len(e) + len(x) for *_, c, e, x in calc.DEFAULT_TAXONOMY)
    n_sql = len(re.findall(r"^\('[^']+', '[^']+', '(?:contains|exact|exclude)'\)", sql, re.M))
    assert n_sql == n_code, (n_sql, n_code)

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
    assert rows[1]["is_internal"] is True
    assert calc.refund_diff(rows, {"refund_amount": 8000, "cancel_refund": 0}) == 0
    assert calc.refund_diff(rows, {"refund_amount": 7999}) == 1
    assert calc.diff_ok(1, 2) and not calc.diff_ok(5000, 2)


def test_needs_save():
    today = date(2026, 12, 4)
    old_save = datetime(2026, 12, 3, 23, 0, tzinfo=KST)
    now_save = datetime(2026, 12, 4, 1, 0, tzinfo=KST)
    assert calc.needs_save(date(2026, 12, 1), None, today, "v8", 35)
    assert calc.needs_save(date(2026, 12, 1), {"cache_version": "v7", "saved_at": now_save}, today, "v8", 35)
    assert calc.needs_save(date(2026, 12, 1), {"cache_version": "v8", "saved_at": old_save}, today, "v8", 35)
    assert not calc.needs_save(date(2026, 12, 1), {"cache_version": "v8", "saved_at": now_save}, today, "v8", 35)
    far = today - timedelta(days=60)
    assert not calc.needs_save(far, {"cache_version": "v8", "saved_at": old_save}, today, "v8", 35)


def test_memo_groups_keep_keywords():
    """[P7-1b-3] 분류 완료 메모에 '자동 · 키워드' 근거를 보여주기 위해 묶음에 키워드를 싣는다."""
    res = calc.resolve(1, "밥 이물질", TAX, {}, {})
    rows = [{"detail_id": 1, "memo": "밥 이물질", "qty": 1, "amount_vat": 4400, "category": res["name"],
             "major": res["major"], "kind": res["kind"], "candidates": res["candidates"], "keywords": res["keywords"]}]
    g = calc.memo_groups(rows)[0]
    assert g["kind"] == "auto" and g["category"] == "이물질" and g["keywords"] == ["이물"]
