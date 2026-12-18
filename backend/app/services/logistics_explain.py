"""[P8-0b-9] 물류비 산출 상세 (GET /logistics/explain) — 화면 '산출 상세' 원천.

금액은 cost_view 결과 그대로 (checks = 상세 합 vs 화면 금액). 이 파일은 '어떻게 나왔나'만 펼친다.
- 인건비: 인력 × 날짜 / 차량비·유류비: 차량 × 날짜 / 유류비 추정·예상: 차량 × 월 산출식 (fuel_est_calc 같은 함수)
- 보정 참고: 마감 달 (주유 기록 ÷ 경로 기준) 연료별 중앙값 × 경로 기준 — 어느 합계에도 넣지 않음
- 합계 밖·미배분: 자차·차량 미판정 경로 기준, 경로 밖 거리 추정, 미마감, 계정 미지정, 취소 손실, 접수 주문
"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta

from app.services import calendar_service, dash_db, ev_rate_service
from app.services import fuel_est_calc as fe
from app.services import logistics_explain_calc as xc
from app.services.assign_service import Assign
from app.services.logistics_calc import month_days, vehicle_costs
from app.services.manager_service import today
from app.services.operating_days import Operated
from app.services.route_fuel_calc import NAVER_DEFAULT_MILEAGE
from app.services.route_fuel_service import route_fuel

logger = logging.getLogger("logistics_explain")
CAL_MONTHS = 3
FUEL_LABEL = {"gasoline": "휘발유", "diesel": "경유", "lpg": "LPG", "ev": "전기"}
SQL_PERIODS = """SELECT vehicle_id, category, amount, start_date, end_date FROM vehicle_period_costs
    WHERE deleted_at IS NULL AND start_date <= :b AND end_date >= :a"""
SQL_EXPENSES = """SELECT vehicle_id, category, expense_date, amount FROM vehicle_expenses
    WHERE deleted_at IS NULL AND expense_date BETWEEN :a AND :b"""
SQL_LOGS = """SELECT vehicle_id, fuel_date, total_amount, supply_amount FROM fuel_logs
    WHERE deleted_at IS NULL AND fuel_date BETWEEN :a AND :b"""
SQL_CLOSED = "SELECT close_month FROM fuel_closings WHERE released_at IS NULL"


def _ym(v) -> tuple[int, int]:
    return (v.year, v.month) if hasattr(v, "year") else (int(str(v)[:4]), int(str(v)[5:7]))


def _month_runs(y: int, mo: int, t: date, ops=None, rf=None) -> dict:
    """fuel_est_calc.run_days 그달 결과 (cost_view와 같은 입력). ops·rf 없으면 그달 전체로 다시 판정."""
    if ops is None:
        mf = date(y, mo, 1)
        mt = month_days(mf)[-1]
        a = Assign(mf, mt)
        ops = Operated(mf, mt, a)
        rf, _ = route_fuel(mf, mt, a)
    ncp = {(d, int(m)): int(x["ncp"] or 0) for (d, m), x in rf.items() if (d.year, d.month) == (y, mo)}
    return fe.run_days({d: per for d, per in ops.by_day.items() if (d.year, d.month) == (y, mo)}, ncp, t)


def _records(a: date, b: date, deductible: set) -> tuple[dict, dict]:
    from app.services.fuel_log_service import log_cost          # 함수 안 import = 순환 import 방지
    amt: dict = {}
    cnt: dict = {}
    for lg in dash_db.rows(SQL_LOGS, {"a": a, "b": b}):
        k = (int(lg["vehicle_id"]), lg["fuel_date"].year, lg["fuel_date"].month)
        amt[k] = amt.get(k, 0) + int(log_cost(lg, lg["vehicle_id"] in deductible))
        cnt[k] = cnt.get(k, 0) + 1
    return amt, cnt


def _calibration(to: date, t: date, ftype: dict, deductible: set, closed: set) -> tuple[dict, list[str]]:
    months = sorted(ym for ym in closed if ym <= (to.year, to.month))[-CAL_MONTHS:]
    if not months:
        return {}, []
    rec, _ = _records(date(*months[0], 1), month_days(date(*months[-1], 1))[-1], deductible)
    base: dict = {}
    for y, mo in months:
        for (vid, _, _), rv in _month_runs(y, mo, t).items():
            base[(vid, y, mo)] = sum(rv["cells"].values())
    return xc.ratio_samples(rec, base, ftype, set(months)), [f"{y}-{m:02d}" for y, m in months]


def explain(frm: date, to: date) -> dict:
    from app.services import logistics_service as ls
    from app.services.fuel_log_service import fuel_by_day
    started = time.perf_counter()
    timing: dict = {}
    view = ls.cost_view(frm, to, cells_out=True)
    timing["cost_view"] = round(time.perf_counter() - started, 2)
    s = time.perf_counter()
    t = today()
    T = view["totals"]
    cells = view.pop("cells", None) or []
    names = {a["manager_id"]: a["manager_name"] for a in view["accounts"]}

    def nm(m):
        return names.get(m) or (ls.NO_ACCOUNT if m is None else f"계정 {m}")

    vinfo = {int(v["id"]): v for v in dash_db.rows(
        "SELECT id, plate_no, fuel_type, fuel_efficiency, vat_deductible FROM vehicles")}
    ftype = {vid: v.get("fuel_type") for vid, v in vinfo.items()}
    deductible = {vid for vid, v in vinfo.items() if v.get("vat_deductible")}
    p = {"a": frm, "b": to}
    periods = dash_db.rows(SQL_PERIODS, p)
    expenses = dash_db.rows(SQL_EXPENSES, p)
    lo = min([frm.replace(day=1)] + [r["start_date"] for r in periods])
    hi = max([month_days(to)[-1]] + [r["end_date"] for r in periods])
    is_open = calendar_service.open_checker(lo, hi)
    days = [frm + timedelta(days=i) for i in range((to - frm).days + 1)]
    asg = Assign(frm, to)
    ops = Operated(frm, to, asg)
    rf, rf_notes = route_fuel(frm, to, asg)
    vcost = vehicle_costs(periods, expenses, deductible, is_open, frm, to)
    fuel_days, fuel_closed = fuel_by_day(frm, to, is_open, deductible)
    closed_all = {_ym(r["close_month"]) for r in dash_db.rows(SQL_CLOSED)}
    ev_cfg, _ = ev_rate_service.basis()

    # ---------- 차량 × 날짜 ----------
    V: dict = {}

    def vday(vid: int, d: date) -> dict:
        return V.setdefault(vid, {}).setdefault(d, {"date": d.isoformat(), "accounts": [], "operated": False, "route_m": 0,
                                                     "route_ms": 0, "base": 0, "vehicle_cost": 0, "fuel": 0, "fuel_kind": None})
    for d in days:
        for vid, mids in (ops.users(d) or {}).items():
            if mids:
                x = vday(int(vid), d)
                x["operated"] = True
                x["accounts"] = [nm(int(m)) for m in mids]
        for vid, amt in (vcost.get(d) or {}).items():
            vday(int(vid), d)["vehicle_cost"] += int(amt)
        for vid, amt in (fuel_days.get(d) or {}).items():
            x = vday(int(vid), d)
            x["fuel"] += int(amt)
            x["fuel_kind"] = "마감" if (d.year, d.month) in fuel_closed else "마감 전 입력"
    own = {"n": 0, "base": 0, "km": 0.0, "items": []}
    nov = {"n": 0, "base": 0, "km": 0.0, "items": []}
    for (d, mid), r in sorted(rf.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        if not frm <= d <= to:
            continue
        vid = asg.vehicle(d, mid)
        if vid:
            x = vday(int(vid), d)
            x["route_m"] += int(r["route_m"])
            x["route_ms"] += int(r["route_ms"] or 0)
            x["base"] += int(r["ncp"] or 0)
            continue
        b = own if (asg.day(d).get(mid) or {}).get("basis") == "own" else nov
        km = round(int(r["route_m"]) / 1000, 1)
        b["n"] += 1
        b["base"] += int(r["ncp"] or 0)
        b["km"] = round(b["km"] + km, 1)
        b["items"].append({"date": d.isoformat(), "account": nm(int(mid)), "km": km, "base": int(r["ncp"] or 0)})

    # ---------- 차량 × 월: 기록 / 추정 / 예상 산출식 ----------
    rec_amt, rec_cnt = _records(frm.replace(day=1), month_days(to)[-1], deductible)
    ratios, cal_months = _calibration(to, t, ftype, deductible, closed_all)
    months_out: dict = {}
    for y, mo in sorted({(d.year, d.month) for d in days}):
        mf = date(y, mo, 1)
        mt = month_days(mf)[-1]
        closed = (y, mo) in fuel_closed
        run = _month_runs(y, mo, t, ops, rf) if (closed or (frm <= mf and mt <= to)) else _month_runs(y, mo, t)
        opened = [x for x in month_days(mf) if is_open(x)]
        past_open = sum(1 for x in opened if x <= t)
        fut_open = [x for x in opened if x > t]
        vids = {v for (v, _, _) in run} | {v for (v, yy, mm) in rec_amt if (yy, mm) == (y, mo)}
        for vid in sorted(vids):
            rv = run.get((vid, y, mo))
            rec = rec_amt.get((vid, y, mo), 0)
            ratio = (ratios.get(xc.fuel_group(ftype.get(vid))) or {}).get("ratio")
            base = sum(rv["cells"].values()) if rv else 0
            row = {"month": f"{y}-{mo:02d}", "closed": closed, "rec": rec, "rec_n": rec_cnt.get((vid, y, mo), 0),
                   "run_days": rv["days"] if rv else 0, "routed_days": rv["routed"] if rv else 0, "avg": rv["avg"] if rv else 0,
                   "base": base, "ratio": ratio, "adj_ref": xc.adj(base, ratio),
                   "rec_ratio": round(rec / base, 2) if base and rec else None, "applied": 0, "formula": None}
            if not rv:
                row["kind"] = "기록만 (운행 없음)"
            elif closed and rec:
                row["kind"] = "기록 (마감)"
            elif closed:
                ev = ftype.get(vid) == "ev"
                row.update(kind="추정 · 회사 충전" if ev else "추정 · 주유 기록 없음",
                           applied=sum(v for (d, _), v in rv["cells"].items() if frm <= d <= to),
                           formula={"type": "proxy", "run_days": rv["days"], "routed_days": rv["routed"],
                                    "avg": rv["avg"], "total": base})
            else:
                plan = fe.project(rv, fut_open, past_open)
                vals, ptotal = fe.top_up(plan, rec)
                so_far = sum(rv["cells"].values())
                amt = sum(v for (d, _), v in vals.items() if frm <= d <= to)
                row.update(kind="예상" if (amt or not rec) else "예상 · 기록이 예상 이상 → 추가 0", applied=amt,
                           adj_month_total=xc.adj(ptotal, ratio),
                           formula={"type": "plan", "so_far": so_far, "run_days": rv["days"], "past_open": past_open,
                                    "fut_days": len(fut_open), "rate": round(min(rv["days"] / past_open, 1.0), 2) if past_open else 0,
                                    "avg": rv["avg"], "future": ptotal - so_far, "month_total": ptotal, "rec": rec,
                                    "extra": sum(vals.values())})
            months_out.setdefault(vid, []).append(row)

    vehicles = []
    for vid in sorted(set(V) | set(months_out)):
        v = vinfo.get(vid) or {}
        ft = v.get("fuel_type")
        eff = v.get("fuel_efficiency")
        dd = []
        for d in sorted(V.get(vid, {})):
            x = V[vid][d]
            x["route_km"] = round(x.pop("route_m") / 1000, 1)
            x["route_min"] = round(x.pop("route_ms") / 60000)
            x["moved"] = bool((x["vehicle_cost"] or x["fuel"]) and not x["operated"])   # 운행 없는 날 몫 → 같은 달 운행일로
            dd.append(x)
        vehicles.append({
            "vehicle_id": vid, "plate": v.get("plate_no") or f"차량 {vid}", "fuel_type": FUEL_LABEL.get(ft, ft or "미지정"),
            "eff": float(eff) if eff else float(ev_cfg["ev_km_per_kwh"] if ft == "ev" else NAVER_DEFAULT_MILEAGE),
            "eff_unit": "km/kWh" if ft == "ev" else "km/L",
            "eff_src": "차량 입력" if eff else ("기본 전비 (설정)" if ft == "ev" else "NAVER 기본 연비"),
            "run_days": sum(1 for x in dd if x["operated"]), "routed_days": sum(1 for x in dd if x["route_km"]),
            "route_km": round(sum(x["route_km"] for x in dd), 1), "base": sum(x["base"] for x in dd),
            "vehicle_cost": sum(x["vehicle_cost"] for x in dd), "fuel": sum(x["fuel"] for x in dd),
            "moved_days": sum(1 for x in dd if x["moved"]), "months": months_out.get(vid, []), "days": dd})

    # ---------- 요약 · 합계 밖 · 검산 ----------
    fut = {k: int(x) for k, x in (T.get("future") or {}).items() if x}
    fut_cost = sum(x for k, x in fut.items() if k in ls.COST_KEYS)
    rec_total = int(T["cost_total"]) - fut_cost
    summary = {"rec": rec_total, "proxy_add": int(T.get("fuel_proxy") or 0),
               "with_proxy": rec_total + int(T.get("fuel_proxy") or 0), "future_cost": fut_cost,
               "plan_add": int(T.get("fuel_plan") or 0), "with_plan": int(T["cost_total"]) + int(T.get("fuel_plan") or 0),
               "rev_actual": int(T["net_revenue"]), "rev_plan": int((view.get("rev_plan") or {}).get("total") or 0),
               "rev_order": int(T.get("rev_order") or 0)}
    flow = [{"key": k, "label": lb, "state": st, "formula": f, "source": src, "amount": int(T.get(k) or 0),
             "future": fut.get(k, 0)} for k, lb, st, f, src in xc.FLOW]
    labor = xc.labor_rows(cells, _worker_names(), t.isoformat())
    off = 0
    for v in vehicles:
        for m in v["months"]:
            if m["formula"] and m["formula"]["type"] == "proxy" and m["adj_ref"]:
                off += max(0, m["adj_ref"] - m["base"])
            elif m["formula"] and m.get("adj_month_total"):
                off += max(0, m["adj_month_total"] - m["formula"]["month_total"])
    na = next((a for a in view["accounts"] if a["manager_id"] is None), None)
    open_months = [f"{y}-{m:02d}" for y, m in sorted({(d.year, d.month) for d in days}) if (y, m) not in fuel_closed]
    excluded = [
        {"key": "own", "label": "자차 계정 경로 기준 유류비", "amount": own["base"], "n": own["n"], "km": own["km"],
         "note": "자차는 인건비에 유류비 포함 → 물류비 유류비 0원 (참고 칸 NCP에만 보임)", "items": own["items"]},
        {"key": "no_vehicle", "label": "차량 미판정 계정 경로 기준 유류비", "amount": nov["base"], "n": nov["n"], "km": nov["km"],
         "note": "그날 계정에 차량이 판정되지 않음 (담당 인력·차량 이력 없음) → 유류비 배분 대상 아님. 인력 › 차량 이용 확인",
         "items": nov["items"]},
        {"key": "off_route", "label": "경로 밖 거리 추정 (복귀·출퇴근·충전 이동·실주행 연비)", "amount": off,
         "note": "추정·예상은 배송 구간 경로만 셈 → 보정 참고 − 경로 기준 (참고, 어느 합계에도 넣지 않음)"},
        {"key": "unclosed", "label": "유류비 미마감 달", "amount": int(T.get("fuel_est") or 0), "months": open_months,
         "note": "마감 전 입력분만 반영 — 마감하면 확정, 기록 없는 회사 차량은 추정으로 넘어감"},
        {"key": "no_account", "label": f"'{ls.NO_ACCOUNT}'로 들어간 비용", "amount": int(na["cost_total"]) if na else 0,
         "note": "물류비 합계에는 포함 · 계정이 없어 노선·고객사 배분에서는 따로 표시 (확인 사항 참고)"},
        {"key": "cancel_loss", "label": "배송 취소로 받지 못한 매출", "amount": int(T.get("cancel_loss") or 0),
         "note": "순매출에서 이미 뺀 금액 (참고)"},
        {"key": "rev_order", "label": "오늘 이후 이미 접수된 주문", "amount": summary["rev_order"],
         "note": "순매출 아님 — 순매출 예상과 비교용"},
    ]
    sum_m = lambda kind: sum(m["applied"] for v in vehicles for m in v["months"] if m["formula"] and m["formula"]["type"] == kind)  # noqa: E731
    checks = [
        {"label": "인건비", "detail": sum(r["actual"] for r in labor), "view": int(T["labor"])},
        {"label": "인건비 예상", "detail": sum(r["est"] for r in labor), "view": int(T["labor_est"])},
        {"label": "연장 예상", "detail": sum(r["ot"] for r in labor), "view": int(T["ot_expected"])},
        {"label": "차량비", "detail": sum(v["vehicle_cost"] for v in vehicles), "view": int(T["vehicle"])},
        {"label": "유류비 기록", "detail": sum(v["fuel"] for v in vehicles), "view": int(T["fuel"]) + int(T["fuel_est"])},
        {"label": "유류비 추정", "detail": sum_m("proxy"), "view": int(T.get("fuel_proxy") or 0)},
        {"label": "유류비 예상 추가", "detail": sum_m("plan"), "view": int(T.get("fuel_plan") or 0)},
    ]
    for c in checks:
        c["diff"] = c["detail"] - c["view"]
    timing["explain"] = round(time.perf_counter() - s, 2)
    logger.info("explain %s~%s %s", frm, to, timing)
    return {"from": frm.isoformat(), "to": to.isoformat(), "today": t.isoformat(), "summary": summary, "flow": flow,
            "labor": labor, "vehicles": vehicles,
            "fuel_ratio": {"months": cal_months, "groups": ratios, "rule": xc.RATIO_RULE},
            "plan": {"rev": view.get("rev_plan"), "future": fut}, "excluded": excluded, "checks": checks,
            "notes": rf_notes, "timing": timing}


def _worker_names() -> dict:
    try:
        return {int(r["id"]): r["name"] for r in dash_db.rows("SELECT id, name FROM workers")}
    except Exception:  # noqa: BLE001 - 이름은 표시용
        logger.exception("인력 이름 조회 실패")
        return {}
# END logistics_explain.py
