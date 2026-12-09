"""[P7-2b-5] 매출 관리 — 판매된 모든 상품 기준 (상품 행 → 배송 건 금액 · 노선 미연결 · 라인업 표)."""
from datetime import date

from app.services import sales_calc as c

D = date(2026, 1, 5)


def ln(**kw):
    x = dict(work_date=D, delivery_id="u1", address_id=1, account_id=10, route_meal="lunch",
             is_internal=False, cancelled=False, is_refund=False, amount_ex=1000)
    x.update(kw)
    return x


def test_line_money():
    m = c.line_money([ln(), ln(is_refund=True, amount_ex=300), ln(is_internal=True, amount_ex=500),
                      ln(is_internal=True, is_refund=True, amount_ex=100), ln(cancelled=True, amount_ex=700),
                      ln(cancelled=True, is_refund=True, amount_ex=200)])
    assert m == {"gross_revenue": 1000, "refund_amount": 300, "net_revenue": 700,
                 "cancel_loss": 500, "internal_net": 400}


def test_apply_lines_override_and_unlinked():
    stops = [{"work_date": D, "stop_key": "u1", "meal": "lunch", "manager_id": 7, "manager_name": "A",
              "account_id": 10, "gross_revenue": 1, "refund_amount": 0, "net_revenue": 1, "cancel_loss": 0,
              "internal_net": 0, "meals": 3},
             {"work_date": date(2026, 1, 6), "stop_key": "u9", "net_revenue": 55, "meal": "lunch"}]
    lines = [ln(), ln(delivery_id=None, address_id=2, account_id=20, route_meal="dinner", amount_ex=400),
             ln(work_date=date(2026, 1, 6), delivery_id="u9", amount_ex=999)]
    out = c.apply_lines(stops, lines, {D}, lambda a: ("서울", "강남구") if a == 2 else (None, None))
    assert out[0]["net_revenue"] == 1000 and out[0]["meals"] == 3 and out[0]["manager_id"] == 7
    assert out[1]["net_revenue"] == 55                       # 배송 기록 없는 날 = 그대로
    u = out[2]
    assert u["unlinked"] and u["meal"] == "dinner" and u["net_revenue"] == 400 and u["gu"] == "강남구"
    cur = [out[0], u]
    t = c.totals(cur, D, D, lambda d: True)
    assert t["stops"] == 1 and t["net_revenue"] == 1400       # 미연결은 배송지 수 제외, 금액 포함
    rows = {r["key"]: r for r in c.by_key(cur, "manager")}
    assert rows["unlinked"]["label"] == "노선 미연결" and rows["unlinked"]["stops"] == 0
    assert [r["net_revenue"] for r in c.pick_meal(cur, "dinner")] == [400]


def test_lineup_rows_all_products():
    def p(**kw):
        x = dict(work_date=D, product_id=4, product_name="가정식", lineup="gajung", meal="lunch",
                 is_internal=False, cancelled=False, is_refund=False, qty=2, amount_ex=16000)
        x.update(kw)
        return x
    rows = [p(), p(product_id=35, meal="dinner", qty=1, amount_ex=8000), p(is_refund=True, qty=1, amount_ex=8000),
            p(is_internal=True, qty=3, amount_ex=24000), p(cancelled=True, qty=5, amount_ex=40000),
            p(product_id=5, product_name="곱빼기", lineup=None, qty=1, amount_ex=9000)]
    r = {x["key"]: x for x in c.lineup_rows(rows, "all")}
    assert list(r) == ["gajung", "p5"]
    g = r["gajung"]
    assert g["meal"] == "mix" and g["qty"] == 2 + 1 - 1 + 3 and g["internal_qty"] == 3
    assert g["net_revenue"] == 16000 - 8000 + 8000
    assert r["p5"]["group"] == "other" and r["p5"]["label"] == "곱빼기" and r["p5"]["net_revenue"] == 9000
    assert [x["key"] for x in c.lineup_rows(rows, "dinner")] == ["35"]
