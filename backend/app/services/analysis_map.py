"""[P8-b-1] 매출·비용 지도 조회 — 금액 = 매출·비용 분석 고객사 순위와 같은 기준. SELECT만 (저장·물류비 합계 불변).

- 비용: fact_cost_stop 배송 건 줄 → analysis_service._alloc(백업 대기·결원 재분류 → 공통비 상한) → common_shares
- 매출: [P8-b-2g-1] 분석 화면 배송 건 금액(판매된 모든 상품). 분석 화면 순매출과의 차이 = 노선 미연결 매출 (checks.off_map = 0)
- 추정·예상(est): 순위와 같은 고객사별 금액(analysis_service._est)을 그 고객사 배송 건 이동 거리 비중으로 배송지에 나눔
"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta

from app.services import analysis_calc as ac
from app.services import analysis_map_calc as mc
from app.services import analysis_map_insight as mi   # [P8-b-2b] 유형·왜·구·출발지 격자
from app.services import analysis_links as links   # [P8-b-1c]
from app.services import analysis_basis as basis   # [P8-b-1e-4b]
from app.services import analysis_service as an
from app.services import calendar_service, dash_db
from app.services import sales_calc as calc
from app.services import sales_service as ss

logger = logging.getLogger(__name__)

SQL_LINES = """
SELECT c.work_date, c.manager_key, c.line_no, c.row_kind, c.extra_kind, c.stop_key, c.account_id, c.meal, c.is_internal,
       COALESCE(c.address_id, (SELECT s.address_id FROM fact_stop_day s
                               WHERE s.work_date = c.work_date AND s.stop_key = c.stop_key LIMIT 1)) AS address_id,
       1 AS n, c.cost_total, c.dist_m, c.entry_m, c.drive_ms, c.entry_ms, c.extra_ms, c.dwell_ms, c.fuel, c.flags
FROM fact_cost_stop c WHERE c.work_date BETWEEN :a AND :b
"""
SQL_REV = """
SELECT address_id, account_id, manager_id, meal, SUM(net_revenue) AS rev
FROM fact_stop_day WHERE work_date BETWEEN :a AND :b AND NOT is_internal AND NOT cancelled
GROUP BY 1, 2, 3, 4
"""
SQL_PLACES = """
SELECT DISTINCT ON (address_id) address_id, address_name AS name, gu, lat, lng
FROM fact_stop_day WHERE work_date BETWEEN :a AND :b AND address_id IS NOT NULL AND lat IS NOT NULL AND lng IS NOT NULL
ORDER BY address_id, work_date DESC
"""

SQL_MEALS = """
SELECT address_id, gu, account_id, SUM(meals) AS m_all, SUM(lunch_meals) AS m_lunch, SUM(dinner_meals) AS m_dinner
FROM fact_stop_day WHERE work_date BETWEEN :a AND :b AND NOT is_internal AND NOT cancelled AND address_id IS NOT NULL
GROUP BY address_id, gu, account_id
"""   # [P8-b-2d] 권역 현황 — 구별 식수·고객사 수


def _rev_rows(stops) -> list[dict]:
    """[P8-b-2g-1] 지도 매출 = 분석 화면과 같은 배송 건 금액 (판매된 모든 상품, sales_calc.apply_lines).
    노선 미연결(배송 기록 없는 주문)·직원식·취소 제외 -> 지도 밖 매출 = 노선 미연결 매출만."""
    acc: dict = {}
    for s in stops:
        if s.get("unlinked") or s.get("is_internal") or s.get("cancelled"):
            continue
        k = (s.get("address_id"), s.get("account_id"), s.get("manager_id"), s.get("meal"))
        acc[k] = acc.get(k, 0) + int(s.get("net_revenue") or 0)
    return [{"address_id": a, "account_id": c, "manager_id": m, "meal": ml, "rev": v}
            for (a, c, m, ml), v in acc.items()]


_RECON_COL = {"lunch": "lunch_meals", "dinner": "dinner_meals"}


def _recon(stops, meal: str) -> dict:
    """[P8-b-2g-2] 데이터 대사 — 분석 화면 배송 건 전체를 지도 반영과 제외 사유별로 나눔 (지도 하단 표).
    금액: 지도 반영·노선 미연결·주소 없음 = 순매출, 직원식 = 직원식 매출, 취소 = 취소 손실."""
    col = _RECON_COL.get(meal, "meals")
    out = {k: {"n": 0, "meals": 0, "net": 0} for k in ("map", "unlinked", "internal", "cancelled", "no_addr")}
    for s in stops:
        if s.get("unlinked"):
            k, money = "unlinked", s.get("net_revenue")
        elif s.get("is_internal"):
            k, money = "internal", s.get("internal_net")
        elif s.get("cancelled"):
            k, money = "cancelled", s.get("cancel_loss")
        elif s.get("address_id") is None:
            k, money = "no_addr", s.get("net_revenue")
        else:
            k, money = "map", s.get("net_revenue")
        b = out[k]
        b["n"] += 1
        b["meals"] += int(s.get(col) or 0)
        b["net"] += int(money or 0)
    return out


def _origin(notes: list) -> dict | None:
    """[P8-b-2b] 격자 기준점 = 현재 출발지(물류센터). 실패하면 출발지 격자만 생략 (점·구는 그대로)."""
    try:
        from app.services import route_leg_service as rls
        o = rls._origin()
        return {"lat": float(o["lat"]), "lng": float(o["lng"])}
    except Exception:  # noqa: BLE001
        logger.exception("출발지 좌표 조회 실패")
        notes.append("출발지 좌표를 읽지 못해 출발지 기준 격자를 생략했습니다")
        return None


def map_view(frm: date, to: date, meal: str = "all", est: bool = False) -> dict:
    t0 = time.time()
    x = an._load(frm, to, meal)
    a, b = x["a"], x["b"]
    p = {"a": a, "b": b}
    lines = an._alloc(SQL_LINES, a, b)
    shares, unalloc = ac.common_shares(lines)
    cs = ac.cost_summary(lines, meal, shares, unalloc)
    places = {int(r["address_id"]): r for r in dash_db.rows(SQL_PLACES, p)}
    est_acc = None
    if est:
        e = an._est(x, meal)
        est_acc = (e or {}).get("by_acc") or None
        if not est_acc:
            x["notes"].append("추정·예상 없음 — 전체 식사 탭에서만, 이 기간 금액 0")
    lk = links.load(x["notes"])   # [P8-b-1c] 부속 배송지 → 본 배송지 점 · 고객사 묶음 (표시 기준만, 합계 불변)
    lines = lk.remap_lines(lines, places)
    rev_rows = lk.remap_rev(_rev_rows(x["stops"]), places)   # [P8-b-2g-1] 분석 화면과 같은 원천
    if est_acc:
        est_acc = lk.sum_by_rep(est_acc)
    raw, routes, info = mc.build_points(lines, shares, places, rev_rows, est_acc, meal)
    is_open = calendar_service.open_checker(a, b)
    days = sum(1 for i in range((b - a).days + 1) if is_open(a + timedelta(days=i)))
    use_est = bool(est_acc)
    pts, avg = mc.finish(raw, use_est, days)

    acc_ids = {k for q in raw for k in q["accounts"] if k != mc.NO_KEY}
    acc_name = ss._account_names(acc_ids) if acc_ids else {}
    acc_name.update(lk.labels())   # [P8-b-1c] 묶음 대표 = 표시 이름
    mgr_name = {int(r["manager_key"]): r.get("manager_name") for r in x["cost_day"] if r.get("manager_name")}
    for s in x["stops"]:
        if s.get("manager_id") is not None and s.get("manager_name"):
            mgr_name.setdefault(int(s["manager_id"]), s["manager_name"])
    for q in pts:
        q["accounts"] = sorted(({"key": k, "name": "고객사 미연결" if k == mc.NO_KEY else acc_name.get(k, f"고객사 {k}"), **v}
                                for k, v in q["accounts"].items()), key=lambda v: -v["rev"])
        q["route_name"] = mgr_name.get(q["route"]) if q["route"] is not None else None
    ins = mi.insight(pts, avg, days, mgr_name)   # [P8-b-2b] 점마다 type·reasons·why · 유형 요약 · 구
    unrec_rev = 0   # [P8-b-1e-4b] 노선 보기 = 2026-11-29 이전 석식 매출을 석식 운행 노선으로 (점·격자·지도 합계 불변)
    if meal == "all" and a <= basis.UNTIL:
        try:
            adds, un = {}, 0
            for mv in basis._legacy(a, min(b, basis.UNTIL))["moves"]:
                if mv["key"] == basis.bc.UNREC_KEY:
                    un += int(mv["net"])
                    continue
                adds[int(mv["key"])] = adds.get(int(mv["key"]), 0) + int(mv["net"])
            for k, v in adds.items():
                routes.setdefault(k, {"rev": 0, "cost": 0, "est": 0, "n": 0, "dist_m": 0, "addr": set()})["rev"] += v
            unrec_rev = un
            if un:
                x["notes"].append(f"노선 보기: 2026-11-29 이전 석식 매출 {un:,}원은 석식 운행 기록이 없어 노선에서 뺌 "
                                  f"(배송지 점·격자는 그대로) — '{basis.bc.UNREC_NAME}'")
        except Exception:  # noqa: BLE001 - 보정 실패 = 배송 기록 기준 노선
            logger.exception("지도 노선 석식 보정 실패")
            x["notes"].append("노선 보기 석식 보정 실패 — 배송 기록 기준 노선 매출로 표시")
    else:
        basis._meal_note(x, meal)
    by_id = {q["address_id"]: q for q in pts}
    run: dict = {}   # [P8-b-2j-7] 노선별 운행일 (배송 건 줄 기준) — 노선 성격·같은 날 운행
    for r in lines:
        if r.get("row_kind") == "stop" and not r.get("is_internal") and r.get("manager_key") is not None:
            run.setdefault(int(r["manager_key"]), set()).add(str(r.get("work_date")))
    rts = mc.route_rows(routes, by_id, use_est, avg, days, run_days=run)
    for r in rts:
        r["name"] = "계정 없음" if r["key"] == mc.NO_KEY else (mgr_name.get(r["key"]) or f"계정 {r['key']}")

    rev_total = int(calc.totals(x["stops"], a, b, is_open).get("net_revenue") or 0)
    unlinked_rev = sum(int(s.get("net_revenue") or 0) for s in x["stops"] if s.get("unlinked"))   # [P8-b-2g-1]
    R = sum(q["rev"] for q in pts)
    base = sum(q["direct"] + q["common"] for q in pts)
    est_pts = sum(q["est"] for q in pts)
    share = cs["direct"] + cs["ops"] - cs["internal_direct"] - cs["internal_common"]
    # [P8-b-2a-1] 전체 물류비(그리드 뷰 카드 = fact_cost_day) = 지도 몫 + 예외 비용 + 직원식 + 배분 불가 공통비
    inter = cs["internal_direct"] + cs["internal_common"]
    total_cost = sum(int(r.get("cost_total") or 0) for r in x["cost_day"]) if meal == "all" else None
    whole = {"total": total_cost, "share": share, "exc": cs["exc"], "internal": inter, "ops_unalloc": cs["ops_unalloc"],
             "off_map": share - base,
             "ratio": round(total_cost * 100 / rev_total, 2) if total_cost is not None and rev_total else None}
    zero = [q for q in pts if q["rev"] <= 0]
    band_rows = []
    for i, lab in enumerate(mc.BAND_LABEL):
        g = [q for q in pts if q["band"] == i]
        band_rows.append({"band": i, "label": lab, "n": len(g), "rev": sum(q["rev"] for q in g),
                          "excess": sum(q["excess"] for q in g)})
    origin = _origin(x["notes"])   # [P8-b-2b]
    gm = {str(s): mi.grid_m(pts, s, avg, days, origin) for s in mi.GRID_SIZES} if origin else {}
    on_map = sum(q["cost"] for q in pts if q.get("lat") is not None)
    gchk = max((abs(sum(c["cost"] for c in v) - on_map) for v in gm.values()), default=0)
    gstats: dict = {}   # [P8-b-2d] 권역 현황 — 구별 식수·고객사 수 (금액은 ins["gu"] 그대로)
    try:
        col = {"lunch": "m_lunch", "dinner": "m_dinner"}.get(meal, "m_all")
        meals_by: dict = {}
        acc_by: dict = {}
        for r in dash_db.rows(SQL_MEALS, p):
            aid = r.get("address_id")
            g = (places.get(int(aid)) or {}).get("gu") or r.get("gu") or mi.NO_GU
            v = int(r.get(col) or 0)
            meals_by[g] = meals_by.get(g, 0) + v
            if r.get("account_id") is not None and v > 0:
                acc_by.setdefault(g, set()).add(int(r["account_id"]))
        gstats = {g: {"meals": v, "accounts": len(acc_by.get(g, ()))} for g, v in meals_by.items()}
    except Exception:  # noqa: BLE001 - 실패해도 금액 지도는 그대로
        logger.exception("권역 현황 식수 조회 실패")
        x["notes"].append("권역 현황: 식수·고객사 수 조회 실패 — 금액만 표시")
        gstats = {}
    recon = _recon(x["stops"], meal)   # [P8-b-2g-2] 데이터 대사
    recon["visits"] = sum(q["n"] for q in pts)
    meals_chk = (recon["map"]["meals"] - sum(v["meals"] for v in gstats.values())) if gstats else 0
    out = {
        "meta": {**an._meta(x, meal), "est": use_est},
        "bands": list(mc.BANDS), "band_rows": band_rows,
        "summary": {"rev": R, "rev_total": rev_total, "off_map_rev": rev_total - R, "cost": base, "est": est_pts,
                    "avg_ratio": round(avg * 100, 2) if avg else None, "points": len(pts), "days": days,
                    "n": sum(q["n"] for q in pts), "unmapped_cost": info["unmapped_cost"],
                    "est_unplaced": info["est_unplaced"],
                    "zero_rev": {"n": len(zero), "cost": sum(q["cost"] for q in zero)}, "unrec_rev": unrec_rev, "unlinked_rev": unlinked_rev, "whole": whole},
        "points": pts,
        "types": ins["types"], "base": ins["base"], "gu": ins["gu"], "origin": origin, "grid_m": gm,   # [P8-b-2b]
        "routes": rts, "gu_stats": gstats, "recon": recon,
        "checks": {"gu": ins["check"], "grid": gchk, "meals": meals_chk, "off_map": rev_total - R - unlinked_rev, "total": (total_cost - share - cs["exc"] - inter - cs["ops_unalloc"]) if total_cost is not None else 0,
                   "route_rev": sum(r["rev"] for r in rts) + unrec_rev - R, "cost": base + info["unmapped_cost"] - share,
                   "est": (est_pts + info["est_unplaced"] - sum(int(v or 0) for v in est_acc.values())) if use_est else 0},
    }
    logger.info("analysis map %s~%s %s est=%s %.2fs 점 %d", a, b, meal, use_est, time.time() - t0, len(pts))
    return out
# END analysis_map.py
