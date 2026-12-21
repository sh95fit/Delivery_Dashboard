from datetime import date

from app.services import analysis_calc as ac
from app.services import analysis_explain_calc as ec

D, E = date(2026, 11, 4), date(2026, 11, 5)


def _r(d, mk, kind, cost):
    stop = kind is None
    return {"work_date": d, "manager_key": mk, "row_kind": "stop" if stop else "extra", "extra_kind": kind,
            "account_id": 1 if stop else None, "meal": "lunch" if stop else None, "is_internal": False, "n": 1,
            "cost_total": cost, "extra_ms": 0, "drive_ms": 0, "entry_ms": 0, "dist_m": 0, "entry_m": 0,
            "fuel": 0, "charge": 0}


M, ML, H, B = ({"backup": False, "pay_type": "monthly"}, {"backup": False, "pay_type": "monthly", "has_log": True},
               {"backup": False, "pay_type": "hourly"}, {"backup": True, "pay_type": "monthly"})
ROLES = {(D, 12): B, (D, 14): ML, (D, 7): H, (D, 8): M, (E, 12): B, (E, 14): M, (E, 8): M}
ALLOC = [_r(D, 12, None, 20000), _r(D, 12, "off_route", 150000), _r(D, 14, "no_delivery", 180000),
         _r(D, 7, "no_delivery", 30000), _r(D, 8, None, 60000),
         _r(E, 12, "no_delivery", 180000), _r(E, 14, "no_delivery", 180000), _r(E, 8, None, 50000)]


def test_reclass_kinds_only():
    out = ac.reclass_backup(ALLOC, ROLES)
    # [P8-a-21c] E 14 = 백업 미배송일이어도 월급제 배송 없는 날 -> 결원(유급)
    assert [r["extra_kind"] for r in out] == [None, "backup_standby", "vacancy_paid", "no_delivery", None,
                                              "backup_standby", "vacancy_paid", None]
    assert (out[2]["vac_why"], out[2]["vac_backup"]) == ("absent", True)   # [P8-a-24b] 기록 있어도 휴무 없으면 결원
    assert (out[6]["vac_why"], out[6]["vac_backup"]) == ("absent", False)
    assert sum(r["cost_total"] for r in out) == sum(r["cost_total"] for r in ALLOC)
    assert ac.reclass_backup(ALLOC, {}) is ALLOC


def test_pool_no_cap_totals():
    out = ac.cap_ops(ac.reclass_backup(ALLOC, ROLES))
    assert not [r for r in out if r["extra_kind"] == "ops_over"]
    shares, unalloc = ac.common_shares(out)
    assert unalloc == {}
    cs = ac.cost_summary(out, "all", shares, unalloc)
    assert (cs["direct"], cs["ops"], cs["exc"], cs["total"]) == (130000, 690000, 30000, 850000)


def test_explain_checks_with_shift():
    mat = ec.matrix([{"row_kind": "stop", "extra_kind": None, "n": 3, "labor": 130000, "cost_total": 130000},
                     {"row_kind": "extra", "extra_kind": "off_route", "n": 1, "labor": 150000, "cost_total": 150000},
                     {"row_kind": "extra", "extra_kind": "no_delivery", "n": 4, "labor": 570000, "cost_total": 570000}])
    out = ac.cap_ops(ac.reclass_backup(ALLOC, ROLES))
    shares, unalloc = ac.common_shares(out)
    cs = ac.cost_summary(out, "all", shares, unalloc)
    assert ec.moved(mat, out) == {}
    rc = ec.reclassed(out)
    assert {r["to_label"] for r in rc if r["to"] == "vacancy_paid"} == {
        ac.EXTRA_LABEL["vacancy_paid"] + " · 백업 대체 배송", ac.EXTRA_LABEL["vacancy_paid"] + " · 대체 배송 없음"}
    shift = sum(r["cost"] for r in rc if r["shift"])
    assert shift == 540000
    assert [c["diff"] for c in ec.checks(mat, {}, cs, 850000, shift)] == [0, 0, 0, 0, 0]


def test_vac_why_off_first():
    """[P8-a-24] 휴무 지정이 근무 기록보다 먼저."""
    roles = {(D, 14): {"backup": False, "pay_type": "monthly", "has_log": True, "off_reason": "annual"}}
    out = ac.reclass_backup([_r(D, 14, "no_delivery", 180000)], roles)
    assert (out[0]["extra_kind"], out[0]["vac_why"], out[0]["vac_off"]) == ("vacancy_paid", "off", "annual")
    rc = ec.reclassed(out)
    assert rc[0]["to_label"] == "유급 휴무 · 연차·휴가 · 대체 배송 없음"
