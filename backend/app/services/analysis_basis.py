"""[P8-b-1e-2] 2026-11-29 이전 석식 복원 · 월 판정 — 분석 화면 연결. 규칙 = analysis_basis_calc (순수 함수).

- 대시보드 DB SELECT만. 저장값 · 물류비 합계 · 고객사 몫 합계 불변. 옮기는 것은 노선 귀속(매출·식수)뿐
- 노선 순위(전체 탭) = 석식 매출을 중식 배송 기록 노선에서 빼서 석식 운행 노선(B) 또는 '석식 노선 미기록'(C·D)으로
- 식사 탭 = 11-29 이전은 비용 쪽 석식 기록이 없어 옮기지 않음, 판정 보류 안내만
- 고객사 순위(전체 탭) = 석식 운행 추정 직접비(dinner_est) · 판정(judge) 표시만, 비용 칸 불변
- 실패해도 기존 화면 그대로 (안내 문구만)
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from app.services import analysis_basis_calc as bc
from app.services import analysis_calc as ac
from app.services import dash_db

logger = logging.getLogger("analysis")
UNTIL = bc.LEGACY_SPLIT_UNTIL
POST_FROM = UNTIL + timedelta(days=1)
MEAL_HOLD = ("2026-11-29 이전은 배송 기록이 중식 1건뿐이라 중식·석식 탭의 매출·비용 구분은 판정 보류 "
             "(석식 매출이 중식 탭에 포함) — 비교는 전체 탭 또는 2026-11-30 이후 기간으로")

_DN_KEYS = """(SELECT DISTINCT work_date, delivery_id FROM fact_sale_line
      WHERE meal = 'dinner' AND delivery_id IS NOT NULL AND work_date BETWEEN :a AND :b)"""
SQL_DN_LINES = f"""
SELECT l.work_date, l.delivery_id, l.account_id, l.address_id, l.meal, l.lineup, l.qty, l.amount_ex,
       l.is_refund, l.cancelled, l.is_internal
FROM fact_sale_line l JOIN {_DN_KEYS} k ON k.work_date = l.work_date AND k.delivery_id = l.delivery_id
"""
SQL_STOP_MGR = f"""
SELECT s.work_date, s.stop_key, s.manager_id
FROM fact_stop_day s JOIN {_DN_KEYS} k ON k.work_date = s.work_date AND k.delivery_id = s.stop_key
"""
SQL_SPLIT = """
SELECT c.work_date, c.stop_key, c.account_id, c.manager_key, COALESCE(s.meals, 0) AS meals
FROM fact_cost_stop c
LEFT JOIN fact_stop_day s ON s.work_date = c.work_date AND s.stop_key = c.stop_key
WHERE c.row_kind = 'stop' AND 'dinner_split' = ANY(c.flags) AND c.work_date BETWEEN :a AND :b
"""
SQL_POST = """
SELECT account_id, work_date, SUM(cost_total) AS c FROM fact_cost_stop
WHERE row_kind = 'stop' AND meal = 'dinner' AND NOT is_internal AND account_id IS NOT NULL AND work_date >= :p
GROUP BY account_id, work_date
"""
SQL_M_COST = """
SELECT date_trunc('month', work_date)::date AS m, SUM(cost_total) AS cost, SUM(labor_est) AS labor_est,
       SUM(ot_expected) AS ot, SUM(fuel_est) AS fuel_est, SUM(fuel_proxy) AS proxy,
       SUM(vehicle) AS vehicle, SUM(incentive) AS inc
FROM fact_cost_day WHERE work_date BETWEEN :a AND :b GROUP BY 1
"""
SQL_M_CLOSE = "SELECT month FROM month_closings WHERE reopened_at IS NULL AND month BETWEEN :a AND :b"
SQL_M_ALLOC = "SELECT month, alloc_saved_at FROM fact_cost_month WHERE month BETWEEN :a AND :b"
SQL_M_LINES = """
SELECT date_trunc('month', work_date)::date AS m, COUNT(*) AS n, SUM(ABS(COALESCE(lines_diff, 0))) AS diff
FROM fact_day WHERE work_date BETWEEN :a AND :b GROUP BY 1
"""
SQL_M_LEAK = """
SELECT date_trunc('month', work_date)::date AS m, SUM(CASE WHEN is_refund THEN -amount_ex ELSE amount_ex END) AS net
FROM fact_sale_line WHERE meal = 'dinner' AND route_meal = 'lunch' AND NOT cancelled AND NOT is_internal
  AND work_date BETWEEN :a AND :b AND work_date >= :p GROUP BY 1
"""


def _month_end(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _n(r: dict, k: str) -> int:
    return int(r.get(k) or 0)


def _legacy(a: date, b: date) -> dict:
    p = {"a": a, "b": b}
    dn = bc.dinner_stops(dash_db.rows(SQL_DN_LINES, p))
    keys, accs, mgrs = set(), set(), {}
    for r in dash_db.rows(SQL_SPLIT, p):
        d = bc._d(r["work_date"])
        keys.add((d, str(r["stop_key"])))
        if r.get("account_id") is None:
            continue
        acc = int(r["account_id"])
        accs.add((d, acc))
        g = mgrs.setdefault((d, acc), {})
        k = int(r["manager_key"])
        g[k] = g.get(k, 0) + max(_n(r, "meals"), 1)
    items = bc.classify(dn, keys, accs)
    stop_mgr = {(bc._d(r["work_date"]), str(r["stop_key"])): r.get("manager_id")
                for r in dash_db.rows(SQL_STOP_MGR, p)}
    post: dict = {}
    for r in dash_db.rows(SQL_POST, {"p": POST_FROM}):
        post.setdefault(int(r["account_id"]), []).append(_n(r, "c"))
    return {"items": items, "moves": bc.route_moves(items, stop_mgr, mgrs), "est": bc.est_dinner(items, post)}


def _months(a: date, b: date, est: dict, moves: list, stops: list) -> list:   # [P8-b-1e-4a] 합계 판정·비교 판정 분리
    ma, mb = max(a, ac.ANALYSIS_FROM).replace(day=1), _month_end(b)
    if ma > mb:
        return []
    p = {"a": ma, "b": mb}
    cost = {bc._d(r["m"]): r for r in dash_db.rows(SQL_M_COST, p)}
    closed = {bc._d(r["month"]) for r in dash_db.rows(SQL_M_CLOSE, p)}
    alloc = {bc._d(r["month"]): r.get("alloc_saved_at") for r in dash_db.rows(SQL_M_ALLOC, p)}
    lines = {bc._d(r["m"]): r for r in dash_db.rows(SQL_M_LINES, p)}
    leak = {bc._d(r["m"]): _n(r, "net") for r in dash_db.rows(SQL_M_LEAK, {**p, "p": POST_FROM})}
    dm: dict = {}
    for v in est.values():
        for ym, amt in v["by_month"].items():
            dm[ym] = dm.get(ym, 0) + int(amt)
    um: dict = {}
    for mv in moves:
        if mv["key"] == bc.UNREC_KEY:
            k = bc._d(mv["work_date"]).strftime("%Y-%m")
            um[k] = um.get(k, 0) + int(mv["net"])
    nm: dict = {}
    for st in stops:
        k = bc._d(st["work_date"]).strftime("%Y-%m")
        nm[k] = nm.get(k, 0) + int(st.get("net_revenue") or 0)
    out, m = [], ma
    while m <= mb:
        c, ln, ym = cost.get(m) or {}, lines.get(m) or {}, m.strftime("%Y-%m")
        checks = [
            {"key": "close", "label": "근무 마감", "ok": m in closed},
            {"key": "alloc", "label": "비용 배분 저장", "ok": alloc.get(m) is not None},
            {"key": "vehicle", "label": "차량비 입력", "ok": _n(c, "vehicle") > 0},
            {"key": "incentive", "label": "인센티브 반영", "ok": _n(c, "inc") > 0},
            {"key": "lines", "label": "매출 행 합계 = 주문 합계", "ok": _n(ln, "n") > 0 and _n(ln, "diff") == 0},
            {"key": "dinner_rec", "label": "석식 배송 기록 (11-30 이후)", "ok": leak.get(m, 0) == 0},
        ]
        led = {"labor_est": _n(c, "labor_est"), "ot_expected": _n(c, "ot"),
               "fuel_est": _n(c, "fuel_est"), "fuel_proxy": _n(c, "proxy")}
        dinner = int(dm.get(ym, 0))
        unc = sum(led.values())   # 월 합계 판정 = 금액 추정만 (석식 귀속은 attr)
        out.append({"month": ym, "cost": _n(c, "cost"), "ledger_est": led, "dinner_est": dinner, "uncertain": unc,
                    "leak": leak.get(m, 0), "checks": checks, "unrec_net": um.get(ym, 0), "net": nm.get(ym, 0),
                    "attr": bc.attr_judge(_n(c, "cost"), nm.get(ym, 0), dinner, um.get(ym, 0)), **bc.month_status(_n(c, "cost"), checks, unc)})
        m = _month_end(m) + timedelta(days=1)
    return out


def _calc(x: dict) -> dict:
    if "basis" not in x:
        a, b = x["a"], x["b"]
        s = _legacy(a, min(b, UNTIL)) if a <= UNTIL else {"items": [], "moves": [], "est": {}}
        s["months"] = _months(a, b, s["est"], s["moves"], x["cur"]["stops"])
        x["basis"] = s
    return x["basis"]


def _meal_note(x: dict, meal: str) -> bool:
    if meal != "all" and x["a"] <= UNTIL:
        if MEAL_HOLD not in x["notes"]:
            x["notes"].append(MEAL_HOLD)
        return True
    return False


def decorate(x: dict, dim: str, rows: list, meal: str, rep=None) -> None:
    """breakdown 행에 반영. rep = 고객사 묶음 대표 합산(analysis_links.sum_by_rep)."""
    if x["a"] > UNTIL or _meal_note(x, meal) or dim not in ("manager", "account"):
        return
    try:
        s = _calc(x)
        if dim == "manager":
            if bc.apply_moves(rows, s["moves"]):
                u = sum(m["net"] for m in s["moves"] if m["key"] == bc.UNREC_KEY)
                x["notes"].append(f"2026-11-29 이전 석식 매출을 중식 배송 기록 노선에서 뺌 — 석식 운행 기록 있는 노선으로 옮기고, "
                                  f"기록 없는 {u:,}원은 '{bc.UNREC_NAME}' 줄 (노선 순매출 합계·물류비 불변)")
        else:
            est = {a: int(v["amount"]) for a, v in s["est"].items()}
            cnt = bc.apply_judge(rows, rep(est) if rep else est)
            if cnt:
                x["notes"].append(f"2026-11-29 이전 석식 운행 추정 직접비 {sum(est.values()):,}원 — 고객사 비용 칸 미포함, "
                                  f"판정 보류 {cnt.get('hold', 0)} · 참고 {cnt.get('note', 0)}곳")
    except Exception:  # noqa: BLE001 - 실패해도 기존 화면
        logger.exception("석식 복원 반영 실패 (%s)", dim)
        x["notes"].append("11-29 이전 석식 복원 계산 실패 — 기존 기준으로 표시")


def overview_block(x: dict, meal: str) -> dict | None:
    _meal_note(x, meal)
    try:
        s = _calc(x)
    except Exception:  # noqa: BLE001
        logger.exception("석식 복원·월 판정 계산 실패")
        x["notes"].append("11-29 이전 석식 복원·월 판정 계산 실패 — 기존 화면 그대로")
        return None
    kinds: dict = {}
    for it in s["items"]:
        k = kinds.setdefault(it["kind"], {"n": 0, "net": 0, "acc": set()})
        k["n"] += 1
        k["net"] += int(it["net"])
        k["acc"].add(it["account_id"])
    unrec = sum(m["net"] for m in s["moves"] if m["key"] == bc.UNREC_KEY)
    est_total = sum(int(v["amount"]) for v in s["est"].values())
    if unrec and meal == "all":
        x["notes"].append(f"2026-11-29 이전 석식 운행 기록 없음: 석식 매출 {unrec:,}원은 담당 노선 미기록 · "
                          f"추정 운행비 {est_total:,}원(직접비, 참고)은 이미 물류비 안에 있음 (새 비용 아님)")
    return {"legacy": x["a"] <= UNTIL, "until": UNTIL.isoformat(), "unrec_net": unrec, "est_total": est_total,
            "kinds": [{"kind": k, "label": bc.KIND_LABEL[k], "n": v["n"], "net": v["net"], "accounts": len(v["acc"])}
                      for k, v in sorted(kinds.items())],
            "est": [{"account_id": a, **v} for a, v in sorted(s["est"].items(), key=lambda t: -t[1]["amount"])],
            "months": s["months"], "judge_ratio": bc.JUDGE_RATIO, "judge_amount": bc.JUDGE_AMOUNT}
# END analysis_basis.py


# ---------------------------------------------------------------- [P8-b-1e-4b] 물류비·매출 관리·지도 공용 (표시 전용)
SQL_DIN_IN = """
SELECT l.work_date, s.manager_id, l.account_id,
       SUM(CASE WHEN l.is_refund THEN -l.amount_ex ELSE l.amount_ex END) AS net
FROM fact_sale_line l JOIN fact_stop_day s ON s.work_date = l.work_date AND s.stop_key = l.delivery_id
WHERE l.meal = 'dinner' AND l.route_meal = 'lunch' AND NOT l.cancelled AND NOT l.is_internal
  AND l.delivery_id IS NOT NULL AND l.work_date BETWEEN :a AND :b
GROUP BY 1, 2, 3
"""


def dinner_in(a: date, b: date):
    """석식 상품이 중식 배송 기록에 붙은 순매출 (fact_sale_line 기준). 실패 = None (화면은 그대로)."""
    try:
        return bc.dinner_in(dash_db.rows(SQL_DIN_IN, {"a": a, "b": b}))
    except Exception:  # noqa: BLE001
        logger.exception("석식 포함 매출 조회 실패 %s~%s", a, b)
        return None
