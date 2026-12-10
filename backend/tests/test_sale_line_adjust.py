"""[P7-2d] 음수 판매 행 = 환불, 주문 합계 보정 행."""
from datetime import date

from app.services import sale_line_calc as slc

T = {"address_ids": [], "account_ids": []}


def raw(**kw):
    r = {"detail_id": 1, "order_id": 10, "account_id": 1, "address_id": 2, "delivery_id": None, "source": "web",
         "product_id": 4, "product_name": "가정식 도시락", "base_price": 8800, "is_refund": 0,
         "price": 8800, "qty": 1, "amount": 8800}
    r.update(kw)
    return r


def order(total):
    return [{"id": 10, "account_id": 1, "address_id": 2, "delivery_id": None, "source": "web",
             "order_meal": "lunch", "total_amount": total}]


def test_negative_sale_becomes_refund():
    ls = slc.build_lines([raw(price=-8800, qty=18, amount=-158400)], date(2023, 3, 9), {}, [], T, {})
    x = ls[0]
    assert x["is_refund"] and x["kind"] == "refund" and x["amount_vat"] == 158400 and x["impact_vat"] == 0
    assert slc.lines_total(ls) == -158400


def test_order_adjust_fills_gap():
    ls = slc.build_lines([raw(detail_id=1, price=8250, qty=38, amount=288),
                          raw(detail_id=2, product_id=2, price=8250, qty=35, amount=288750)],
                         date(2023, 3, 20), {}, [], T, {})
    adj = slc.order_adjust_lines(ls, order(602250), T)
    assert len(adj) == 1
    a = adj[0]
    assert a["amount_vat"] == 313212 and a["impact_vat"] == 313212 and a["detail_id"] == -10
    assert a["kind"] == slc.ADJUST_KIND and a["qty"] == 0
    assert slc.lines_total(ls + adj) == 602250


def test_no_adjust_when_equal_and_negative_gap():
    ls = slc.build_lines([raw()], date(2025, 11, 12), {}, [], T, {})
    assert slc.order_adjust_lines(ls, order(8800), T) == []
    adj = slc.order_adjust_lines(ls, order(0), T)
    assert adj[0]["amount_vat"] == -8800 and slc.lines_total(ls + adj) == 0
