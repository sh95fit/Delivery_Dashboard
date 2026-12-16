from datetime import date

from app.services import analysis_calc as ac

D = date(2026, 11, 4)


def _row(kind, rk, cost, meal="lunch"):
    return {"work_date": D, "manager_key": 12, "row_kind": rk, "extra_kind": kind,
            "account_id": 1 if rk == "stop" else None, "meal": meal, "is_internal": False, "n": 1,
            "cost_total": cost, "extra_ms": 0, "drive_ms": 0, "entry_ms": 0, "dist_m": 0, "entry_m": 0,
            "fuel": 0, "charge": 0}


def test_cap_ops_moves_excess_to_exception():
    alloc = [_row(None, "stop", 10000), _row("off_route", "extra", 90000, None), _row("return", "extra", 10000)]
    out = ac.cap_ops(alloc)
    assert alloc[1]["cost_total"] == 90000
    assert sum(r["cost_total"] for r in out) == 110000
    over = [r for r in out if r["extra_kind"] == "ops_over"]
    assert [r["cost_total"] for r in over] == [76500, 8500] and sum(r["n"] for r in over) == 1
    cs = ac.cost_summary(out, "all")
    assert (cs["direct"], cs["ops"], cs["exc"], cs["total"]) == (10000, 15000, 85000, 110000)


def test_cap_ops_keeps_normal_day():
    alloc = [_row(None, "stop", 10000), _row("return", "extra", 15000)]
    assert ac.cap_ops(alloc) == alloc
