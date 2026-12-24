"""[P8-a-1 · P8-a-4] 매출·비용 분석 조회 — 권한: analysis R (permissions.RULES). 규칙·용어는 analysis_calc.

- 매출 = 매출 관리와 같은 원천·계산 (sales_service.load + sales_calc.totals) -> 같은 순매출
- 비용 = fact_cost_day(전체 물류비) · fact_cost_stop(배분). 대시보드 DB SELECT만
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import date, datetime, timedelta

from sqlalchemy import bindparam, text

from app.database import get_engine

from app.services import analysis_calc as ac
from app.services import analysis_est_calc as aec   # [P8-a-22]
from app.services import analysis_links as links   # [P8-b-1c] 묶음 설정
from app.services import analysis_basis as basis   # [P8-b-1e-2] 11-29 이전 석식 복원·월 판정
from app.services import analysis_place as ap
from app.services import business_days as bdays
from app.services import calendar_service, dash_db
from app.services import sales_calc as calc
from app.services import sales_service as ss
from app.services.day_aggregate import KST

SQL_COST_DAY = ("SELECT work_date, manager_key, manager_name, cost_total FROM fact_cost_day "
                "WHERE work_date BETWEEN :a AND :b")
SQL_ALLOC = """
SELECT c.work_date, c.manager_key, c.row_kind, c.extra_kind, c.account_id, c.meal, c.is_internal,
       COUNT(*) AS n, SUM(c.cost_total) AS cost_total, SUM(c.extra_ms) AS extra_ms,
       SUM(c.drive_ms) AS drive_ms, SUM(c.entry_ms) AS entry_ms, SUM(c.dist_m) AS dist_m, SUM(c.entry_m) AS entry_m,
       SUM(c.fuel + c.fuel_est) AS fuel,
       ROUND(SUM((c.fuel + c.fuel_est) * COALESCE(d.ev_ratio, 0)))::BIGINT AS charge
FROM fact_cost_stop c
LEFT JOIN (SELECT work_date, manager_key,
                  CASE WHEN fuel + fuel_est > 0 THEN fuel_ev::numeric / (fuel + fuel_est) ELSE 0 END AS ev_ratio
           FROM fact_cost_day WHERE work_date BETWEEN :a AND :b) d
  ON d.work_date = c.work_date AND d.manager_key = c.manager_key
WHERE c.work_date BETWEEN :a AND :b
GROUP BY c.work_date, c.manager_key, c.row_kind, c.extra_kind, c.account_id, c.meal, c.is_internal
"""
# [P8-a-9] 권역 순위용 — SQL_ALLOC과 같은 값, 배송 건 줄에 배송지 시·구를 붙여 묶음
SQL_ALLOC_REGION = """
SELECT c.work_date, c.manager_key, c.row_kind, c.extra_kind, c.meal, c.is_internal, s.sido, s.gu,
       COUNT(*) AS n, SUM(c.cost_total) AS cost_total, SUM(c.extra_ms) AS extra_ms,
       SUM(c.drive_ms) AS drive_ms, SUM(c.entry_ms) AS entry_ms, SUM(c.dist_m) AS dist_m, SUM(c.entry_m) AS entry_m,
       SUM(c.fuel + c.fuel_est) AS fuel,
       ROUND(SUM((c.fuel + c.fuel_est) * COALESCE(d.ev_ratio, 0)))::BIGINT AS charge
FROM fact_cost_stop c
LEFT JOIN fact_stop_day s ON c.row_kind = 'stop' AND s.work_date = c.work_date AND s.stop_key = c.stop_key
LEFT JOIN (SELECT work_date, manager_key,
                  CASE WHEN fuel + fuel_est > 0 THEN fuel_ev::numeric / (fuel + fuel_est) ELSE 0 END AS ev_ratio
           FROM fact_cost_day WHERE work_date BETWEEN :a AND :b) d
  ON d.work_date = c.work_date AND d.manager_key = c.manager_key
WHERE c.work_date BETWEEN :a AND :b
GROUP BY c.work_date, c.manager_key, c.row_kind, c.extra_kind, c.meal, c.is_internal, s.sido, s.gu
"""
# [P8-a-10] 통합 배송 건 — 배송 건 줄 + 배송지(fact_stop_day) · 도로명 주소(운영 DB addresses)
SQL_PLACE = """
SELECT c.work_date, c.manager_key, c.meal, c.stop_key, c.account_id, c.is_internal, c.cost_total,
       ('cancelled' = ANY(c.flags)) AS cancelled, s.address_id, s.address_name, s.manager_name,
       s.lat, s.lng, s.meals, s.sido, s.gu
FROM fact_cost_stop c
LEFT JOIN fact_stop_day s ON s.work_date = c.work_date AND s.stop_key = c.stop_key
WHERE c.row_kind = 'stop' AND c.work_date BETWEEN :a AND :b
ORDER BY c.work_date, c.manager_key, c.line_no   -- [P8-b-2j-2] 순서 고정 (묶음 이름 순서·대표 이름이 조회마다 바뀌던 것)
"""
SQL_STREETS = "SELECT id, street_address FROM addresses WHERE id IN :ids"
STREET_TTL = 600
logger = logging.getLogger("analysis")
_street_cache: dict = {}


def _streets(ids: list[int]) -> dict:
    now = time.time()
    need = [i for i in ids if i not in _street_cache or now - _street_cache[i][1] > STREET_TTL]
    if need:
        try:
            with get_engine().connect() as conn:
                for j in range(0, len(need), 500):
                    chunk = need[j:j + 500]
                    got = {int(r["id"]): r["street_address"] for r in conn.execute(
                        text(SQL_STREETS).bindparams(bindparam("ids", expanding=True)), {"ids": chunk}).mappings()}
                    for a in chunk:
                        _street_cache[a] = (got.get(a), now)
        except Exception:  # noqa: BLE001 - 주소를 못 읽으면 좌표로 묶음
            logger.exception("배송지 도로명 주소 조회 실패")
    return {i: _street_cache[i][0] for i in ids if i in _street_cache}


def _places(x: dict, meal: str):
    if "pl" not in x:
        rows = dash_db.rows(SQL_PLACE, {"a": x["a"], "b": x["b"]})
        ids = sorted({int(r["address_id"]) for r in rows if r.get("address_id") is not None}
                     | {int(s["address_id"]) for s in x["stops"] if s.get("address_id") is not None})
        st = _streets(ids)
        ap.annotate(rows, st)
        x["pl"] = (ap.groups_of(rows, meal), ap.ops_ratio(x["alloc"], x["shares"]), ap.place_revenue(x["stops"], st))
    return x["pl"]


def _cards_merged(cards: dict, x: dict, meal: str) -> dict:
    try:
        return ap.card_stops(cards, _places(x, meal)[0])
    except Exception:  # noqa: BLE001
        logger.exception("통합 배송 건 계산 실패 (카드)")
        x["notes"].append("통합 배송 건 계산 실패 — 배송 건은 통합 전 기준")
        return cards


SQL_PROXY = ("SELECT COALESCE(SUM(fuel_proxy), 0) AS p, COALESCE(SUM(fuel_plan), 0) AS q FROM fact_cost_day "
             "WHERE work_date BETWEEN :a AND :b")   # [P8-0b-6] 물류비와 따로 관리하는 참고 금액
SQL_MONTHS = ("SELECT month, alloc_version, alloc_saved_at FROM fact_cost_month "
              "WHERE month BETWEEN :a AND :b ORDER BY month")

SQL_ROLE = """
SELECT k.work_date, k.manager_key, h.pay_type, COALESCE(h.backup_manager, FALSE) AS backup,
       EXISTS (SELECT 1 FROM work_logs l WHERE l.worker_id = h.worker_id AND l.work_date = k.work_date
               AND l.deleted_at IS NULL) AS has_log,
       (SELECT o.reason FROM work_offs o WHERE o.worker_id = h.worker_id AND o.work_date = k.work_date
               AND o.deleted_at IS NULL ORDER BY o.id DESC LIMIT 1) AS off_reason
FROM (SELECT DISTINCT work_date, manager_key FROM fact_cost_stop
      WHERE work_date BETWEEN :a AND :b AND manager_key >= 0) k
LEFT JOIN LATERAL (
    SELECT w.backup_manager, a.worker_id,
           (SELECT r.pay_type FROM worker_pay_rates r
            WHERE r.worker_id = a.worker_id AND r.deleted_at IS NULL AND r.effective_from <= k.work_date
            ORDER BY r.effective_from DESC LIMIT 1) AS pay_type
    FROM worker_accounts a
    JOIN workers w ON w.id = a.worker_id AND w.deleted_at IS NULL
    WHERE a.manager_id = k.manager_key AND a.deleted_at IS NULL AND a.start_date <= k.work_date
      AND (w.end_date IS NULL OR w.end_date >= k.work_date)
      AND NOT EXISTS (SELECT 1 FROM worker_accounts a2
                      WHERE a2.worker_id = a.worker_id AND a2.deleted_at IS NULL
                        AND a2.start_date > a.start_date AND a2.start_date <= k.work_date)
    ORDER BY a.start_date DESC LIMIT 1) h ON TRUE
"""   # [P8-a-21] 날짜·노선별 담당 인력의 백업 관리자 여부·급여 유형 (그날 예외 worker_account_overrides 미반영)


def _roles(a: date, b: date) -> dict:
    try:
        return {(r["work_date"], int(r["manager_key"])): {"backup": bool(r["backup"]), "pay_type": r.get("pay_type"), "has_log": bool(r.get("has_log")),
                 "off_reason": r.get("off_reason")}
                for r in dash_db.rows(SQL_ROLE, {"a": a, "b": b})}
    except Exception:  # noqa: BLE001 - 못 읽으면 재분류 없이 기존 분류
        logger.exception("백업 관리자·급여 유형 조회 실패 — 재분류 없이 계산")
        return {}


SQL_EST = ("SELECT work_date, manager_key, manager_name, fuel_proxy, fuel_plan, route_m FROM fact_cost_day "
           "WHERE work_date BETWEEN :a AND :b AND (fuel_proxy <> 0 OR fuel_plan <> 0)")   # [P8-a-22]


def _est(x: dict, meal: str):
    """[P8-a-22] 유류비 추정·예상 나누기 (전체 식사 탭만). 실패해도 기본 화면은 그대로."""
    if meal != "all" or not x.get("px"):
        return None
    if "est" not in x:
        try:
            x["est"] = aec.build(dash_db.rows(SQL_EST, {"a": x["a"], "b": x["b"]}), x["alloc"])
        except Exception:  # noqa: BLE001
            logger.exception("유류비 추정·예상 나누기 실패")
            x["notes"].append("유류비 추정·예상 나누기 실패 — 포함 보기 사용 불가")
            x["est"] = None
    return x["est"]


def _alloc(sql: str, a: date, b: date) -> list[dict]:
    """[P8-a-21] 배분 줄 -> 백업 대기·결원(유급) 재분류 -> 공통비 상한. 저장값 그대로, 분석 계산에서만."""
    return ac.cap_ops(ac.reclass_backup(dash_db.rows(sql, {"a": a, "b": b}), _roles(a, b)))


SQL_SAVED_TO = "SELECT MAX(work_date) AS m FROM fact_cost_stop"   # [P8-b-2a-1]


def saved_to():
    """[P8-b-2a-1] 비용 배분 저장된 마지막 날. 못 읽으면 None (= 오늘 − COST_LAG_DAYS 기준만)."""
    try:
        r = dash_db.rows(SQL_SAVED_TO, {})
        return r[0]["m"] if r and r[0].get("m") else None
    except Exception:  # noqa: BLE001
        logger.exception("배분 저장 마지막 날 조회 실패")
        return None


def last_day(today: date, st) -> date:
    last = today - timedelta(days=ac.COST_LAG_DAYS)
    return min(last, st) if st else last


def _build(frm: date, to: date, meal: str) -> dict:
    """[P8-b-2j-1] 원천 계산 본문 (전 _load). 재사용은 _load."""
    calc.check(meal=meal)
    now = datetime.now(KST)
    st = saved_to()   # [P8-b-2a-1]
    a, b, notes = ac.clip(frm, to, now.date(), st)
    cur = ss.load(a, b, now)
    for m in dash_db.rows(SQL_MONTHS, {"a": a.replace(day=1), "b": b}):
        if m.get("alloc_saved_at") is None:
            notes.append(f"{m['month']:%Y-%m} 비용 배분 저장 전 — 배분 합계가 물류비와 다를 수 있음")
    pr = (dash_db.rows(SQL_PROXY, {"a": a, "b": b}) or [{}])[0]   # [P8-0b-6]
    px, pq = int(pr.get("p") or 0), int(pr.get("q") or 0)
    if px or pq:
        parts = ([f"유류비 추정(마감 후 추적 안 됨) {px:,}원"] if px else []) + ([f"유류비 예상 추가(마감 전) {pq:,}원"] if pq else [])
        notes.append(" · ".join(parts) + " — 기본 화면 미포함 · 오른쪽 위 '추정·예상 포함'에서 더해 봄 (전체 식사 탭)")
    alloc = _alloc(SQL_ALLOC, a, b)
    shares, unalloc = ac.common_shares(alloc)
    rcs = sum(int(r.get("cost_total") or 0) for r in alloc if r.get("orig_kind") and r.get("extra_kind") != "ops_over")
    if rcs:   # [P8-a-21]
        notes.append(f"백업 관리자 대기·결원(유급, 월급제 배송 없는 날 전부) {rcs:,}원 — 운영 공통비로 분류해 그날 전체 노선 배송 건에 나눔 (물류비 합계·저장값 불변)")
    return {"a": a, "b": b, "last": last_day(now.date(), st), "notes": notes, "cur": cur, "px": px + pq, "stops": calc.pick_meal(cur["stops"], meal),
            "cost_day": dash_db.rows(SQL_COST_DAY, {"a": a, "b": b}),
            "alloc": alloc, "shares": shares, "unalloc": unalloc}



# ---------------------------------------------------------------- [P8-b-2j-1] _load 결과 재사용
# 2026-12-24 측정 (9~11월): _load 2.27s를 overview·explain·breakdown 3개·지도가 각각 다시 계산 → 프로세스 메모리에서 재사용.
# 키 = (분석 범위, 식사, 오늘, 배분 저장 마지막 날, 저장 버전). 버전 = 매출·비용 저장 시각·합계 → facts_worker가 다시 저장하면 새로 계산.
# 돌려줄 때 얕은 복사 + notes 복사 (화면별로 안내 문구를 덧붙임). 매출 채우는 중(pending)·실패 있으면 보관 안 함.
# 근무 기록(SQL_ROLE) 수정은 비용 재저장 전까지 최대 LOAD_TTL초 늦게 반영. 끄기 = 환경변수 ANALYSIS_LOAD_CACHE=0
LOAD_TTL = 300
LOAD_MAX = 6
LOAD_CACHE = os.environ.get("ANALYSIS_LOAD_CACHE", "1") != "0"
SQL_LOAD_VER = """
SELECT (SELECT MAX(saved_at) FROM fact_day WHERE work_date BETWEEN :a AND :b) AS rev_at,
       (SELECT COUNT(*) FROM fact_day WHERE work_date BETWEEN :a AND :b) AS rev_n,
       (SELECT COALESCE(SUM(net_revenue), 0) FROM fact_day WHERE work_date BETWEEN :a AND :b) AS rev_sum,
       (SELECT MAX(saved_at) FROM fact_cost_month WHERE month BETWEEN :m AND :b) AS cost_at,
       (SELECT MAX(alloc_saved_at) FROM fact_cost_month WHERE month BETWEEN :m AND :b) AS alloc_at,
       (SELECT COALESCE(SUM(cost_total), 0) FROM fact_cost_day WHERE work_date BETWEEN :a AND :b) AS cost_sum
"""
_load_cache: dict = {}
_load_locks: dict = {}
_load_guard = threading.Lock()
load_stats = {"build": 0, "hit": 0}


def load_invalidate() -> None:
    with _load_guard:
        _load_cache.clear()


def _load_ver(a: date, b: date):
    try:
        r = dash_db.rows(SQL_LOAD_VER, {"a": a, "b": b, "m": a.replace(day=1)})[0]
        return tuple(str(r.get(k)) for k in ("rev_at", "rev_n", "rev_sum", "cost_at", "alloc_at", "cost_sum"))
    except Exception:  # noqa: BLE001 - 버전 못 읽으면 재사용 안 함
        logger.exception("분석 저장 버전 조회 실패 — 재사용 안 함")
        return None


def _load_view(x: dict) -> dict:
    y = dict(x)
    y["notes"] = list(x["notes"])
    return y


def _load(frm: date, to: date, meal: str) -> dict:
    """[P8-b-2j-1] _build 결과 재사용 — 같은 키는 한 번만 계산 (동시에 온 요청은 기다렸다 받음). 금액 계산 = _build 그대로."""
    if not LOAD_CACHE:
        return _build(frm, to, meal)
    calc.check(meal=meal)
    today_ = datetime.now(KST).date()
    st = saved_to()
    a, b, _ = ac.clip(frm, to, today_, st)
    ver = _load_ver(a, b)
    if ver is None:
        return _build(frm, to, meal)
    key = (a, b, meal, today_, st, ver)
    with _load_guard:
        lock = _load_locks.setdefault(key, threading.Lock())
    with lock:
        hit = _load_cache.get(key)
        if hit and time.time() - hit[0] < LOAD_TTL:
            load_stats["hit"] += 1
            return _load_view(hit[1])
        x = _build(frm, to, meal)
        load_stats["build"] += 1
        cur = x.get("cur") or {}
        if not cur.get("pending") and not cur.get("failed"):
            for fn in (lambda: _places(x, meal), lambda: basis._calc(x)):   # 화면마다 다시 하던 계산 미리 (실패 = 화면에서 다시)
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    logger.exception("분석 재사용 준비 실패 — 화면에서 다시 계산")
            with _load_guard:
                now_t = time.time()
                _load_cache[key] = (now_t, x)
                for k in [k for k, v in _load_cache.items() if now_t - v[0] >= LOAD_TTL]:
                    _load_cache.pop(k, None)
                while len(_load_cache) > LOAD_MAX:
                    _load_cache.pop(min(_load_cache, key=lambda k: _load_cache[k][0]), None)
                for k in [k for k in _load_locks if k not in _load_cache and k != key]:
                    _load_locks.pop(k, None)
        return _load_view(x)


def _meta(x: dict, meal: str) -> dict:
    return {"from": x["a"].isoformat(), "to": x["b"].isoformat(), "meal": meal, "notes": x["notes"],
            "analysis_from": ac.ANALYSIS_FROM.isoformat(), "last": x["last"].isoformat(),   # [P8-b-2a-1]
            "pending": x["cur"]["pending"], "failed": x["cur"]["failed"]}


def overview(frm: date, to: date, meal: str = "all") -> dict:
    x = _load(frm, to, meal)
    a, b = x["a"], x["b"]
    is_open = calendar_service.open_checker(a, b)
    rev = calc.totals(x["stops"], a, b, is_open)
    cs = ac.cost_summary(x["alloc"], meal, x["shares"], x["unalloc"])
    day_total = sum(int(r.get("cost_total") or 0) for r in x["cost_day"])
    nr = int(rev.get("net_revenue") or 0)
    if x.get("px") and nr and meal == "all":   # [P8-0b-6]
        y = day_total + x["px"]
        x["notes"].append(f"참고: 위 금액 포함 시 물류비 {day_total:,} → {y:,}원 · 비용률 {day_total * 100 / nr:.1f}% → {y * 100 / nr:.1f}%")
    by_day: dict = {}
    for s in x["stops"]:
        by_day.setdefault(calc.as_date(s["work_date"]), []).append(s)
    rev_by_day = {d: int(calc.totals(v, d, d, is_open).get("net_revenue") or 0) for d, v in by_day.items()}
    dates = [a + timedelta(days=i) for i in range((b - a).days + 1)]
    ovr = calendar_service.overrides(a, b)   # [P8-a-7] 영업 유형별 = 식사 탭과 무관하게 전체 기준
    special = ac.special_table(dates, x["cur"]["stops"], ac.cost_by_day(x["cost_day"], x["alloc"], "all"),
                               lambda d: ac.day_kind(d, ovr.get(d), bdays.holiday_name(d)))
    est = aec.view(_est(x, meal))   # [P8-a-22]
    return {"basis": basis.overview_block(x, meal), "est": est, "meta": _meta(x, meal), "cards": _cards_merged(ac.use_live_meals(ac.cards(rev, day_total, cs, meal), x["stops"]), x, meal), "kinds": cs["kinds"], "special": special,
            "series": ac.series(dates, rev_by_day, ac.cost_by_day(x["cost_day"], x["alloc"], meal, x["shares"]),
                                is_open)}


def breakdown(frm: date, to: date, dim: str, meal: str = "all") -> dict:
    ac.check_dim(dim)
    x = _load(frm, to, meal)
    if dim == "manager":
        names = {int(r["manager_key"]): r.get("manager_name") for r in x["cost_day"] if r.get("manager_name")}
        for s in x["stops"]:
            if s.get("manager_id") is not None and s.get("manager_name"):
                names.setdefault(int(s["manager_id"]), s["manager_name"])
        rows = ac.rank_managers(x["stops"], x["alloc"], meal, names, x["shares"], x["unalloc"])
    elif dim == "region":
        rows = ac.rank_regions(x["stops"], _alloc(SQL_ALLOC_REGION, x["a"], x["b"]), meal)
    else:
        lk = links.load(x["notes"])   # [P8-b-1c] 담당자가 지정한 같은 고객사 = 대표 고객사 1줄 (합계 불변)
        rows = ac.rank_accounts(x["stops"], x["alloc"], meal, x["shares"], key=lk.acc_key)
        names = ss._account_names([r["key"] for r in rows if r["key"] != ac.NO_KEY] + lk.member_ids())
        for r in rows:
            r["name"] = "고객사 미연결" if r["key"] == ac.NO_KEY else names.get(r["key"], f"고객사 {r['key']}")
        ng = lk.decorate(rows, names)
        if ng:
            x["notes"].append(f"고객사 묶음 {ng}건 적용 — 담당자가 지정한 같은 고객사를 1줄로 표시 (합계 불변)")
    try:
        groups, ratio_of, revenue = _places(x, meal)
        if dim == "account":
            groups, revenue = lk.remap_places(groups, revenue)
        ap.apply_rows(dim, rows, groups, ratio_of, revenue,
                      lambda ks: ss._account_names(k for k in ks if k != ac.NO_KEY))
    except Exception:  # noqa: BLE001
        logger.exception("통합 배송 건 계산 실패 (%s)", dim)
        x["notes"].append("통합 배송 건 계산 실패 — 배송 건은 통합 전 기준")
    est = _est(x, meal)   # [P8-a-22] 노선 = 날짜×노선 그대로 · 고객사 = 배송 건 이동 거리 비중
    if est and dim in ("manager", "account"):
        src = est["by_mgr"] if dim == "manager" else lk.sum_by_rep(est["by_acc"])   # [P8-b-1c]
        for r in rows:
            r["est"] = int(src.get(r["key"], 0))
    basis.decorate(x, dim, rows, meal, lk.sum_by_rep if dim == "account" else None)   # [P8-b-1e-2]
    return {"meta": _meta(x, meal), "dim": dim, "rows": rows}


# ---------------------------------------------------------------- 고객사 비용 근거
SQL_ACC_STOPS = """
SELECT c.work_date, c.manager_key, c.stop_key, c.meal, c.cluster_size, c.flags,
       c.drive_ms, c.dwell_ms, c.extra_ms, c.entry_ms, c.dist_m, c.entry_m,
       c.labor + c.labor_est + c.ot_expected + c.extras + c.vat AS time_cost,
       c.vehicle AS veh_cost, c.fuel + c.fuel_est AS fuel_cost, c.incentive AS inc_cost, c.cost_total,
       s.address_name, s.manager_name, s.meals, c.prev_stop_key, p.address_name AS prev_name
FROM fact_cost_stop c
LEFT JOIN fact_stop_day s ON s.work_date = c.work_date AND s.stop_key = c.stop_key
LEFT JOIN fact_stop_day p ON p.work_date = c.work_date AND p.stop_key = c.prev_stop_key
WHERE c.row_kind = 'stop' AND NOT c.is_internal AND c.work_date BETWEEN :a AND :b AND {acc}{meal}
"""
SQL_ACC_GAPS = """
SELECT g.work_date, g.manager_key, g.ref_stop_key, g.extra_ms, g.cost_total
FROM fact_cost_stop g
JOIN fact_cost_stop c ON c.work_date = g.work_date AND c.manager_key = g.manager_key
 AND c.stop_key = g.ref_stop_key AND c.row_kind = 'stop'
WHERE g.row_kind = 'extra' AND g.extra_kind = 'long_gap' AND g.work_date BETWEEN :a AND :b
  AND NOT c.is_internal AND {acc}{meal}
"""
# 그날 노선 기준 단가의 분모 = cost_alloc_calc 가중치 (시간 TIME_EXTRAS · 차량 VEH_EXTRAS · 거리 return)
SQL_ACC_BASE = """
SELECT f.work_date, f.manager_key, SUM(f.cost_total) AS day_cost,
  SUM(CASE WHEN COALESCE(f.extra_kind, '') <> 'ride_along'
           THEN f.labor + f.labor_est + f.ot_expected + f.extras + f.vat ELSE 0 END) AS time_cost,
  SUM(CASE WHEN f.row_kind = 'stop' THEN f.drive_ms + f.dwell_ms + f.extra_ms + f.entry_ms
           WHEN f.extra_kind IN ('prep','wait','return','after_return','long_gap','off_route') THEN f.extra_ms
           ELSE 0 END) AS time_w,
  SUM(f.vehicle) AS veh_cost,
  SUM(CASE WHEN f.row_kind = 'stop' THEN f.drive_ms + f.dwell_ms + f.extra_ms + f.entry_ms
           WHEN f.extra_kind IN ('return','long_gap') THEN f.extra_ms ELSE 0 END) AS veh_w,
  SUM(f.fuel + f.fuel_est) AS fuel_cost,
  SUM(CASE WHEN f.row_kind = 'stop' THEN f.dist_m + f.entry_m
           WHEN f.extra_kind = 'return' THEN f.dist_m ELSE 0 END) AS dist_w,
  SUM(f.incentive) AS inc_cost,
  SUM(CASE WHEN f.row_kind = 'stop' AND NOT ('cancelled' = ANY(f.flags)) THEN 1 ELSE 0 END) AS live_n,
  SUM(CASE WHEN f.row_kind = 'stop' THEN f.cost_total ELSE 0 END) AS direct_day,
  SUM(CASE WHEN f.extra_kind IN ('prep','return','after_return','wait','off_route','ride_along','after_off')
           THEN f.cost_total ELSE 0 END) AS ops_day,
  BOOL_OR('no_route' = ANY(f.flags)) AS no_route
FROM fact_cost_stop f
JOIN (SELECT DISTINCT c.work_date, c.manager_key FROM fact_cost_stop c
      WHERE c.row_kind = 'stop' AND NOT c.is_internal AND c.work_date BETWEEN :a AND :b AND {acc}{meal}) t
  ON t.work_date = f.work_date AND t.manager_key = f.manager_key
GROUP BY f.work_date, f.manager_key
"""


def account_detail(frm: date, to: date, account_id: int, meal: str = "all") -> dict:
    """고객사 순위 행 펼치기 — 배송 건별 직접비 산출 근거 + 운영 공통비 몫. 합계 = breakdown(account)."""
    calc.check(meal=meal)
    a, b, notes = ac.clip(frm, to, datetime.now(KST).date(), saved_to())   # [P8-b-2a-1]
    p: dict = {"a": a, "b": b}
    aid = int(account_id)
    ids = [aid]
    if aid == ac.NO_KEY:
        acc = "c.account_id IS NULL"
    else:
        ids = links.load(notes).members_of(aid)   # [P8-b-1c] 묶음 대표 = 구성 고객사 전체
        acc = "c.account_id = ANY(:accs)"
        p["accs"] = ids
    ml = ""
    if meal != "all":
        ml = " AND c.meal = :meal"
        p["meal"] = meal
    rows = dash_db.rows(SQL_ACC_STOPS.format(acc=acc, meal=ml), p)
    gaps = dash_db.rows(SQL_ACC_GAPS.format(acc=acc, meal=ml), p)
    bases = dash_db.rows(SQL_ACC_BASE.format(acc=acc, meal=ml), p)
    alloc = _alloc(SQL_ALLOC, a, b)
    shares, _ = ac.common_shares(alloc)
    gshare: dict = {}
    for r, sh in zip(alloc, shares):
        if r["row_kind"] != "stop" or r.get("is_internal") or not ac._meal_ok(r.get("meal"), meal):
            continue
        if ac._key(r.get("account_id")) not in ids:
            continue
        g = gshare.setdefault((ac._iso(r["work_date"]), int(r["manager_key"]), r.get("meal")), [0, 0])
        g[0] += sum(sh.values())
        g[1] += int(r.get("cost_total") or 0)
    return {"meta": {"from": a.isoformat(), "to": b.isoformat(), "meal": meal, "notes": notes},
            "account_id": aid, "members": ids, **ac.account_detail(rows, gaps, bases, gshare)}
