"""[P8-b-1e] 11-29 이전 석식 복원 · 판정 기준."""
from datetime import date

from app.services import analysis_basis_calc as bc

D = date(2026, 11, 2)


def L(sk, acc, meal, qty, amt, lineup="gajung", refund=False, d=D, addr=1):
    return {"work_date": d, "delivery_id": sk, "account_id": acc, "address_id": addr, "meal": meal, "lineup": lineup,
            "qty": qty, "amount_ex": amt, "is_refund": refund, "cancelled": False, "is_internal": False}


def test_classify_moves_visits():
    lines = [L("s1", 359, "lunch", 100, 600000), L("s1", 359, "dinner", 20, 120000),
             L("s1", 359, "dinner", 1, 6000, refund=True), L("s2", 359, "dinner", 4, 0, addr=2),
             L("s3", 2924, "lunch", 50, 300000), L("s3", 2924, "dinner", 60, 400000),
             L("s4", 3131, "dinner", 8, 60000), L("s5", 7, "dinner", 5, 50000, d=date(2026, 11, 30))]
    dn = bc.dinner_stops(lines)
    assert {k[1] for k in dn} == {"s1", "s2", "s3", "s4"}          # 11-30 이후 제외
    assert dn[(D, "s1")]["net"] == 114000 and dn[(D, "s1")]["qty"] == 20
    items = bc.classify(dn, {(D, "s2")}, {(D, 359)})
    assert {it["stop_key"]: it["kind"] for it in items} == {"s1": "B", "s2": "A", "s3": "C", "s4": "D"}
    mv = bc.route_moves(items, {(D, "s1"): 14, (D, "s2"): 15, (D, "s3"): 8, (D, "s4"): 6}, {(D, 359): {15: 4}})
    assert sum(m["net"] for m in mv) == 0 and sum(m["meals"] for m in mv) == 0
    by: dict = {}
    for m in mv:
        by[m["key"]] = by.get(m["key"], 0) + m["net"]
    assert by == {14: -114000, 15: 114000, 8: -400000, 6: -60000, bc.UNREC_KEY: 460000}
    assert bc.extra_visits(items) == {2924: 1, 3131: 1}


def test_b_split_and_same_route():
    it = [{"work_date": D, "stop_key": "x", "account_id": 1, "address_id": 9, "kind": "B", "net": 1001, "qty": 10}]
    by = {m["key"]: m["net"] for m in bc.route_moves(it, {(D, "x"): 3}, {(D, 1): {5: 3, 7: 1}})}
    assert by[3] == -1001 and by[5] + by[7] == 1001 and by[5] > by[7]
    assert bc.route_moves(it, {(D, "x"): 3}, {(D, 1): {3: 4}}) == []   # 같은 노선 = 이동 없음


def test_est_dinner():
    items = [{"kind": "C", "account_id": 1, "work_date": date(2026, 9, d)} for d in (1, 2, 3)]
    items += [{"kind": "D", "account_id": 2, "work_date": D}, {"kind": "B", "account_id": 3, "work_date": D}]
    e = bc.est_dinner(items, {1: [100, 300, 200]})
    assert e[1]["amount"] == 600 and e[1]["sampled"] and e[1]["by_month"] == {"2026-09": 600}
    assert e[2]["unit"] == 200 and not e[2]["sampled"]
    assert 3 not in e


def test_judge_and_month():
    assert bc.judge(1_000_000, 5_000)["state"] == "ok"
    assert bc.judge(100_000, 50_000)["state"] == "note"
    assert bc.judge(400_000, 210_300)["state"] == "hold"
    assert bc.judge(50_000_000, 400_000)["state"] == "ok"
    assert bc.judge(0, 0)["state"] == "ok"
    ok = [{"key": "close", "label": "근무 마감", "ok": True}]
    assert bc.month_status(50_000_000, ok, 100_000)["state"] == "internal"
    assert bc.month_status(50_000_000, ok, 600_000)["state"] == "provisional"
    assert bc.month_status(50_000_000, [{"key": "close", "label": "근무 마감", "ok": False}], 0)["state"] == "hold"
    assert bc.month_status(50_000_000, ok, 0, reconciled=True)["state"] == "fixed"
