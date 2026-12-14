from datetime import date, datetime, timedelta, timezone

from app.services import cost_alloc_calc as ca
from app.services.cost_facts_calc import COST_KEYS, NO_MANAGER
from app.services.route_return_calc import point_key

KST = timezone(timedelta(hours=9))
D = date(2026, 11, 2)
O = {"lat": 37.5, "lng": 127.0}
OO = (37.5, 127.0)
A, B, C, DD = (37.53, 127.0), (37.5302, 127.0), (37.54, 127.01), (37.52, 127.02)
EST = 228_000
MIN = 60_000


def t(h, m, s=0):
    return datetime(2026, 11, 2, h, m, s, tzinfo=KST)


def leg(seq, frm, to, ids, at, dist, dur_min, status="ok"):
    return {"seq": seq, "from_lat": frm[0], "from_lng": frm[1], "to_lat": to[0], "to_lng": to[1],
            "to_stop_ids": ids, "delivered_at": at, "status": status, "distance_m": dist,
            "duration_ms": int(dur_min * MIN)}


def stop(k, meal="lunch", cancelled=False):
    return {"stop_key": k, "account_id": 1, "address_id": ord(k), "meal": meal, "is_internal": False,
            "cancelled": cancelled, "meals": 5}


def worker(**kw):
    w = {"worker_id": 1, "kind": "actual", "labor": 100000, "ot": 0, "ride_along": False, "vat_applied": True,
         "clock_in": "09:00", "clock_out": "14:00", "end_mode": "return"}
    w.update(kw)
    return w


def cell(workers=None, **kw):
    c = {"labor": 100000, "labor_est": 0, "ot_expected": 0, "incentive": 30000, "extras": 0, "vat": 10000,
         "vehicle": 20000, "fuel": 15000, "fuel_est": 0,
         "workers": [worker()] if workers is None else workers}
    c.update(kw)
    return c


LEGS = [leg(1, OO, A, ["a"], t(10, 0), 4000, 10), leg(2, A, B, ["b"], t(10, 0, 20), 30, 0.1),
        leg(3, B, C, ["c"], t(10, 20), 1500, 5)]
STOPS = [stop("a"), stop("b"), stop("c")]
RET = {point_key(*C): {"status": "ok", "distance_m": 5000, "duration_ms": 12 * MIN}}
ESTS = {"a": EST, "b": EST, "c": EST, "d": EST, "x": EST}


def run(c=None, stops=None, legs=None, returns=None, mk=7):
    return ca.allocate(D, mk, c or cell(), STOPS if stops is None else stops, LEGS if legs is None else legs,
                       O, RET if returns is None else returns, ESTS)


def st(rows):
    return {r["stop_key"]: r for r in rows if r["row_kind"] == "stop"}


def ex(rows):
    return {r["extra_kind"]: r for r in rows if r["row_kind"] == "extra"}


def test_key_groups_cover_cost_keys():
    groups = ca.TIME_KEYS + ca.VEH_KEYS + ca.DIST_KEYS + ca.COUNT_KEYS
    assert sorted(groups) == sorted(COST_KEYS)


def test_split_int():
    assert sum(ca.split_int(10, [1, 1, 1])) == 10
    assert ca.split_int(5, [0, 0]) == [3, 2]
    assert sum(ca.split_int(-7, [1, 2])) == -7
    assert ca.split_int(0, [1, 2]) == [0, 0]


def test_dwell_est():
    assert ca.dwell_est_ms(5, (6.0, 5), {"01-09": 4.0}) == 300000
    assert ca.dwell_est_ms(5, None, {"01-09": 4.0}) == 240000
    assert ca.meal_bucket(55) == "50+"


def test_basic_day():
    rows = run()
    assert ca.check(rows, cell()) == {}
    s, e = st(rows), ex(rows)
    assert s["a"]["cluster_id"] == s["b"]["cluster_id"] and s["a"]["cluster_size"] == 2
    assert "batch_complete" in s["b"]["flags"] and "first_surrogate" in s["a"]["flags"]
    assert "detour_maybe" in s["c"]["flags"]
    assert set(e) == {"prep", "return", "after_return"}
    assert e["prep"]["extra_ms"] == 50 * MIN
    assert (e["return"]["extra_ms"], e["return"]["dist_m"]) == (12 * MIN, 5000)
    assert e["after_return"]["extra_ms"] == 208 * MIN
    assert sum(r["entry_ms"] for r in s.values()) > 0
    assert [s[k]["incentive"] for k in "abc"] == [10000, 10000, 10000]


def test_long_gap_stays_linked():
    legs = LEGS[:2] + [leg(3, B, C, ["c"], t(11, 0), 1500, 5)]
    rows = run(legs=legs)
    assert ca.check(rows, cell()) == {}
    s, e = st(rows), ex(rows)
    assert e["long_gap"]["extra_ms"] == 3_580_000 - 300_000 - EST - 30 * MIN
    assert e["long_gap"]["ref_stop_key"] == "c" and s["c"]["extra_ms"] == 30 * MIN
    assert "long_gap" in s["c"]["flags"]


def test_ride_along_is_extra():
    c = cell(workers=[worker(), worker(worker_id=2, ride_along=True, labor=40000, vat_applied=False)], labor=140000)
    rows = run(c=c)
    assert ca.check(rows, c) == {}
    assert ex(rows)["ride_along"]["labor"] == 40000


def test_last_stop_no_return():
    c = cell(workers=[worker(end_mode="last_stop")])
    rows = run(c=c)
    assert ca.check(rows, c) == {}
    e = ex(rows)
    assert set(e) == {"prep", "after_off"}
    assert e["after_off"]["extra_ms"] == 220 * MIN and e["after_off"]["cost_total"] == 0


def test_two_blocks_wait():
    legs = LEGS + [leg(4, OO, DD, ["d"], t(17, 0), 3000, 8)]
    ret = {**RET, point_key(*DD): {"status": "ok", "distance_m": 3500, "duration_ms": 9 * MIN}}
    c = cell(workers=[worker(clock_out="19:00")])
    rows = run(c=c, stops=STOPS + [stop("d", "dinner")], legs=legs, returns=ret)
    assert ca.check(rows, c) == {}
    kinds = [r["extra_kind"] for r in rows if r["row_kind"] == "extra"]
    assert kinds.count("return") == 2
    assert ex(rows)["wait"]["extra_ms"] == (16 * 60 + 52 - (10 * 60 + 32)) * MIN


def test_no_route_equal():
    rows = run(legs=[])
    assert ca.check(rows, cell()) == {}
    s = st(rows)
    assert all("no_route" in s[k]["flags"] for k in "abc")
    assert sorted(s[k]["vehicle"] for k in "abc") == [6666, 6667, 6667]


def test_cancelled_zero():
    rows = run(stops=STOPS + [stop("x", cancelled=True)])
    assert ca.check(rows, cell()) == {}
    s = st(rows)
    assert s["x"]["cost_total"] == 0 and s["a"]["incentive"] == 10000


def test_no_delivery_and_unassigned():
    rows = run(stops=[], legs=[])
    assert ca.check(rows, cell()) == {} and set(ex(rows)) == {"no_delivery"}
    rows = run(mk=NO_MANAGER)
    assert ca.check(rows, cell()) == {} and set(ex(rows)) == {"unassigned"}


def test_legacy_dinner_split():
    legs = LEGS + [leg(4, C, DD, ["d"], t(16, 0), 3000, 8)]
    ret = {**RET, point_key(*DD): {"status": "ok", "distance_m": 3500, "duration_ms": 9 * MIN}}
    c = cell(workers=[worker(clock_out="19:00")])
    rows = run(c=c, stops=STOPS + [stop("d")], legs=legs, returns=ret)
    assert ca.check(rows, c) == {}
    s, e = st(rows), ex(rows)
    kinds = [r["extra_kind"] for r in rows if r["row_kind"] == "extra"]
    assert kinds.count("return") == 2 and "long_gap" not in kinds
    assert "dinner_split" in s["d"]["flags"]
    assert e["wait"]["extra_ms"] == (15 * 60 + 51 - (10 * 60 + 32)) * MIN
    assert e["wait"]["vehicle"] == 0


def test_after_cutoff_no_split():
    legs = LEGS + [leg(4, C, DD, ["d"], t(16, 0), 3000, 8)]
    rows = ca.allocate(date(2026, 12, 2), 7, cell(), STOPS + [stop("d")], legs, O, RET, ESTS)
    assert ca.check(rows, cell()) == {}
    kinds = [r["extra_kind"] for r in rows if r["row_kind"] == "extra"]
    assert "wait" not in kinds and "long_gap" in kinds


def test_monthly_off_route():
    c = cell(workers=[worker(kind="monthly", clock_in=None, clock_out=None, vat_applied=False)], vat=0)
    rows = run(c=c)
    assert ca.check(rows, c) == {}
    s, e = st(rows), ex(rows)
    assert "off_route" in e and "prep" not in e
    assert e["off_route"]["extra_ms"] == 8 * 60 * MIN - 42 * MIN
    assert e["off_route"]["vehicle"] == 0
    assert e["off_route"]["labor"] > sum(r["labor"] for r in s.values())


def test_monthly_no_route_off_route():
    c = cell(workers=[worker(kind="monthly", clock_in=None, clock_out=None)])
    rows = run(c=c, legs=[])
    assert ca.check(rows, c) == {}
    s, e = st(rows), ex(rows)
    assert e["off_route"]["extra_ms"] == 8 * 60 * MIN - 3 * EST
    assert sorted(s[k]["vehicle"] for k in "abc") == [6666, 6667, 6667]
