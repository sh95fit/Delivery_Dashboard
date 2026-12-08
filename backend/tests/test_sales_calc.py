"""[P7-1c] 매출 관리 집계 순수 함수."""
from datetime import date

from app.permissions import resolve
from app.services import sales_calc as c

TUE, WED, MON = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 7)


def is_open(d):
    return d.weekday() != 6


def stop(d, meal="lunch", mid=15, acc=100, net=1000, gu="강남구", lineups=None, key=None):
    return {"work_date": d, "stop_key": key or f"{d}-{mid}-{acc}-{meal}", "meal": meal,
            "manager_id": mid, "manager_name": None if mid is None else f"M{mid}",
            "account_id": acc, "address_id": acc * 10, "address_name": f"A{acc}",
            "sido": "서울" if gu else None, "gu": gu, "cancelled": False,
            "gross_revenue": net + 100, "refund_amount": 100, "net_revenue": net,
            "cancel_loss": 0, "internal_net": 0, "meals": 10,
            "lunch_meals": 10 if meal == "lunch" else 0, "dinner_meals": 10 if meal == "dinner" else 0,
            "lineups": lineups or {}}


def test_bucket_week_starts_monday():
    assert c.bucket_of(date(2026, 12, 6), "week") == "2026-11-30"
    assert c.bucket_of(MON, "week") == "2026-12-07"
    assert c.bucket_of(TUE, "month") == "2026-12"
    assert c.bucket_of(TUE, "year") == "2026"


def test_series_fills_empty_buckets():
    s = c.series([stop(TUE)], TUE, date(2026, 12, 3), "day", is_open)
    assert [b["key"] for b in s] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert [b["net_revenue"] for b in s] == [1000, 0, 0]
    w = c.series([], date(2026, 11, 30), MON, "week", is_open)
    assert [(b["key"], b["start"], b["end"], b["open_days"]) for b in w] == [
        ("2026-11-30", "2026-11-30", "2026-12-06", 6), ("2026-12-07", "2026-12-07", "2026-12-07", 1)]


def test_totals_average_per_open_day():
    t = c.totals([stop(TUE, net=1000), stop(WED, net=3000, acc=200)], TUE, WED, is_open)
    assert (t["net_revenue"], t["open_days"], t["avg_net"], t["accounts"], t["stops"]) == (4000, 2, 2000, 2, 2)


def test_pick_meal_and_weekday():
    st = [stop(TUE), stop(TUE, meal="dinner", net=500), stop(WED)]
    assert [s["net_revenue"] for s in c.pick_meal(st, "dinner")] == [500]
    rows = c.by_weekday(st, TUE, WED, is_open)
    assert [(r["label"], r["net_revenue"], r["open_days"]) for r in rows] == [("화", 1500, 1), ("수", 1000, 1)]


def test_by_key_unknown_labels():
    rows = {r["key"] for r in c.by_key([stop(TUE, gu=None), stop(TUE, mid=None, acc=200)], "region")}
    assert rows == {"주소 미확인", "서울 강남구"}
    assert {r["key"]: r["label"] for r in c.by_key([stop(TUE, mid=None)], "manager")} == {"none": "미배정"}


def test_lineup_uses_product_meal():
    lu = {"4": {"qty": 3, "amount": 300, "internal_qty": 0},
          "2": {"qty": 2, "amount": 200, "internal_qty": 1},
          "21": {"qty": 1, "amount": 100, "internal_qty": 0}}
    st = [stop(TUE, meal="lunch", lineups=lu)]          # 혼합 배송: 중식 배송 건에 석식 상품
    allr = {r["key"]: r for r in c.by_lineup(st, "all")}
    assert (allr["gajung"]["qty"], allr["gajung"]["net_revenue"], allr["gajung"]["meal"]) == (5, 500, "mix")
    assert allr["gajung"]["label"] == "가정식 도시락" and allr["pilot"]["qty"] == 1
    assert [(r["key"], r["label"], r["qty"]) for r in c.by_lineup(st, "dinner")] == [("2", "가정식", 2)]


def test_compare_keeps_lost_rows():
    cur = c.with_share(c.by_key([stop(TUE, acc=100, net=1000)], "account"))
    prev = c.with_share(c.by_key([stop(TUE, acc=100, net=800), stop(TUE, acc=200, net=500)], "account"))
    rows = {r["key"]: r for r in c.with_compare(cur, prev)}
    assert (rows["100"]["delta"], rows["100"]["delta_rate"]) == (200, 0.25)
    assert rows["200"]["only_prev"] and rows["200"]["delta"] == -500


def test_refund_report_pareto_and_stop_link():
    stops = [stop(TUE, key="dlv-1", mid=15), stop(WED, mid=21, acc=300)]
    rows = [
        {"work_date": TUE, "detail_id": 1, "order_id": 1, "account_id": 100, "address_id": 1000,
         "delivery_id": "dlv-1", "product_id": 4, "qty": 1, "amount_vat": 8800, "amount_ex": 8000,
         "memo": "배송지연", "category": "배송지연", "major": "배송", "kind": "auto", "comp": [], "incident": None},
        {"work_date": WED, "detail_id": 2, "order_id": 2, "account_id": 300, "address_id": 3000,
         "delivery_id": None, "product_id": 35, "qty": 2, "amount_vat": 4400, "amount_ex": 4000,
         "memo": "16일 변질(할인적용)", "category": "변질", "major": "품질", "kind": "memo",
         "comp": ["할인"], "incident": "16일"},
    ]
    r = c.refund_report(rows, stops, TUE, WED, "day")
    assert r["total"] == {"n": 2, "qty": 3, "amount_vat": 13200, "amount_ex": 12000}
    assert [(x["category"], x["cum_share"]) for x in r["by_category"]] == [("배송지연", 0.6667), ("변질", 1.0)]
    assert r["by_category"][1]["manual"] == 1
    assert r["trend"]["buckets"] == ["2026-12-01", "2026-12-02"]
    items = {x["detail_id"]: x for x in r["items"]}
    assert items[1]["manager_name"] == "M15"                                        # delivery_id로 연결
    assert (items[2]["manager_name"], items[2]["product_meal"]) == ("M21", "dinner")  # 같은 날·같은 주소로 연결


def test_day_base_sums_totals():
    b = c.day_base([{"refund_amount": 10, "cancel_refund": 2}, {"refund_amount": 5}, None])
    assert (b["refund_amount"], b["cancel_refund"], b["gross_revenue"]) == (15, 2, 0)


def test_sales_permission_rule():
    assert resolve("/api/sales/overview", "GET") == ("sales", "R")
    assert resolve("/sales/refunds", "POST") == (None, None)      # 쓰기 API 없음 → 기본 차단
