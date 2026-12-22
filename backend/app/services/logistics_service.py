"""S3-P1 물류비 (계정 × 일자) — 매출 대비 비용 확인용. 지급·제출 금액이 아님 (근무표·급여와 별개).

금액 기준
- 매출 = 순매출(부가세 제외). 부가세는 회사 이익이 아니므로 뺀다.
- 비용 = 실제 부담액. 부가세 공제 차량은 부가세 붙는 항목만 공급가액, 그 외는 입력 금액 그대로.
- 정규직 월급, 차량 기간 비용은 영업일로 나눈다 (calendar_service).
규칙(순수 함수)은 logistics_calc 참고."""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from app.services import calendar_service, dash_db
from app.services.assign_service import Assign
from app.services.operating_days import Operated
from app.services.cost_calc import days_incl, effective_on
from app.services.day_aggregate import KST
from app.services.logistics_calc import day_note, labor_day, month_days, split_even, vat_split, vehicle_costs
from app.services.manager_service import today
from app.services.route_fuel_service import route_fuel

MAX_DAYS = 366   # 1년(윤년 포함). 느리면 줄인다
logger = logging.getLogger("logistics")

COST_KEYS = ("labor", "labor_est", "ot_expected", "incentive", "extras", "vat", "vehicle", "fuel", "fuel_est")
REF_KEYS = ("ncp_fuel", "calc_fuel", "route_m", "route_ms", "cancel_loss", "fuel_ev", "fuel_proxy", "fuel_plan")   # 참고 칸 — cost_total에 넣지 않음 (route_ms = 주행 시간, cancel_loss = S3-P2f 배송 취소로 받지 못한 매출, 순매출에서 이미 뺌)
NO_ACCOUNT = "계정 미지정"
FUTURE_KEYS = COST_KEYS + ("fuel_plan",)   # [P8-0b-6] 오늘 이후 날짜 몫 (화면 기록 기준 보기에서 뺌)


def _blank() -> dict:
    return {"net_revenue": 0, "rev_order": 0, **{k: 0 for k in COST_KEYS + REF_KEYS}}   # [P8-0b-7] rev_order = 오늘 이후 접수 주문(참고)


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _group(rows: list[dict], key: str) -> dict:
    out: dict = {}
    for r in rows:
        out.setdefault(r[key], []).append(r)
    return out


def _finish(x: dict) -> dict:
    cost = sum(int(x[k]) for k in COST_KEYS)
    rev = int(x["net_revenue"])
    return {**x, "cost_total": cost, "profit": rev - cost,
            "cost_ratio": round(cost * 100 / rev, 1) if rev > 0 else None,
            "route_km": round(int(x.get("route_m") or 0) / 1000, 1),
            "route_min": round(int(x.get("route_ms") or 0) / 60000)}


def _hm(v) -> str | None:   # [P8-0b-2a] TIME -> HH:MM (없으면 None)
    return None if v is None else str(v)[:5]


def _timed(timing: dict, key: str, fn):
    s = time.perf_counter()
    try:
        return fn()
    finally:
        timing[key] = round(time.perf_counter() - s, 2)


def cost_view(frm: date, to: date, cells_out: bool = False) -> dict:
    if to < frm:
        raise ValueError("조회 종료일이 시작일보다 빠릅니다")
    if days_incl(frm, to) > MAX_DAYS:
        raise ValueError(f"조회 기간은 {MAX_DAYS}일 이내로 지정하세요")
    from app.services.incentive_service import _build, _managers, _owner   # 함수 안 import = 순환 import 방지
    from app.services.revenue_service import _views

    t = today()
    now = datetime.now(KST)
    started = time.perf_counter()
    timing: dict[str, float] = {}
    days = [frm + timedelta(days=i) for i in range(days_incl(frm, to))]
    cells: dict[tuple[date, int | None], dict] = {}
    names: dict[int | None, str] = {}
    issues: list[dict] = []

    def cell(d: date, mid: int | None) -> dict:
        return cells.setdefault((d, mid), _blank())

    def add(level: str, msg: str, link: dict | None = None) -> None:
        issues.append({"level": level, "msg": msg, "link": link})   # [S3-P2j] link = {to, label} 바로가기

    ym = frm.strftime("%Y-%m")
    link_month = {"to": f"/ops/work?tab=month&month={ym}", "label": "근무 기록 › 월 표"}
    link_workers = {"to": "/settings/workers", "label": "인력 관리"}
    link_vehicles = {"to": "/settings/vehicles", "label": "차량 관리"}

    # [S3-P2i] 부가세 기준 금액 {(인력, 연, 월): {(일자, 계정): 금액}} — 계약 '부가세 적용' 인력만
    vbase: dict[tuple[int, int, int], dict[tuple[date, int | None], int]] = {}

    def add_vat_base(wid: int, d: date, mid: int | None, amt: int) -> None:
        if amt:
            b = vbase.setdefault((wid, d.year, d.month), {})
            b[(d, mid)] = b.get((d, mid), 0) + int(amt)        

    # 운영 DB 조회(매출·인센티브)는 오래 걸리므로 동시에 띄워 두고, 기다리는 동안 대시보드 DB 계산을 한다
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_rev = ex.submit(_timed, timing, "revenue", lambda: _views(frm, to, now))
        f_inc = ex.submit(_timed, timing, "incentive", lambda: _build(frm, to, detail=False))

        # ---------- 영업일 ----------
        s = time.perf_counter()
        p = {"a": frm, "b": to}
        periods = dash_db.rows("""SELECT vehicle_id, category, amount, start_date, end_date FROM vehicle_period_costs
            WHERE deleted_at IS NULL AND start_date <= :b AND end_date >= :a""", p)
        lo = min([frm.replace(day=1)] + [r["start_date"] for r in periods])
        hi = max([month_days(to)[-1]] + [r["end_date"] for r in periods])
        is_open = calendar_service.open_checker(lo, hi)
        month_open: dict[tuple[int, int], list[date]] = {}

        def open_in_month(d: date) -> list[date]:
            k = (d.year, d.month)
            if k not in month_open:
                month_open[k] = [x for x in month_days(d) if is_open(x)]
            return month_open[k]

        asg = Assign(frm, to)   # [P8-a-24] 인건비(시급제 결근 추정)·차량비·유류비가 같이 씀
        ops = Operated(frm, to, asg)
        act = {(_d(x), int(m)) for x, m in ops.active}
        # ---------- 인건비 ----------
        workers = dash_db.rows("""SELECT id, name, active, start_date, end_date, last_pay_full, last_pay_amount
            FROM workers WHERE deleted_at IS NULL""")
        rates = _group(dash_db.rows("SELECT * FROM worker_pay_rates WHERE deleted_at IS NULL"), "worker_id")
        accs = _group(dash_db.rows(
            "SELECT worker_id, manager_id, start_date FROM worker_accounts WHERE deleted_at IS NULL"), "worker_id")
        logs = {(r["worker_id"], r["work_date"]): r for r in dash_db.rows(
            "SELECT * FROM work_logs WHERE deleted_at IS NULL AND work_date BETWEEN :a AND :b", p)}
        offs = {(r["worker_id"], r["work_date"]) for r in dash_db.rows(
            "SELECT worker_id, work_date FROM work_offs WHERE deleted_at IS NULL AND work_date BETWEEN :a AND :b", p)}
        owned: dict[tuple[int, date], int] = {}
        for o in dash_db.rows("""SELECT worker_id, work_date, manager_id FROM incentive_owners
                                 WHERE deleted_at IS NULL AND mode = 'replace' AND work_date BETWEEN :a AND :b ORDER BY id""", p):
            owned.setdefault((o["worker_id"], o["work_date"]), int(o["manager_id"]))
        missing: dict[str, list[str]] = {}
        absent: dict[str, list[str]] = {}   # [P8-a-24] 시급제: 근무 기록·노선 배송 모두 없는 지난 근무일 = 결근 추정 0원
        unpaid: dict[str, list[str]] = {}   # [P8-0c-2] 근무 마감 달 기록 없는 근무일 = 지급 없음
        wclosed = {r["month"] for r in dash_db.rows(
            "SELECT month FROM month_closings WHERE reopened_at IS NULL AND month BETWEEN :a AND :b",
            {"a": frm.replace(day=1), "b": to})}
        wdetail: dict[tuple[date, int | None], list[dict]] = {}   # [P8-0b-2a] 계정×일 인력별 내역 (cells_out 전용)
        no_acc: dict[str, int] = {}
        no_acc_days: dict[str, list[date]] = {}        
        nocontract: set[str] = set()
        no_end: set[str] = set()
        for w in workers:
            wid, rs = w["id"], rates.get(w["id"], [])
            end = w.get("end_date")                     # [S2-P0c] 퇴사일까지는 활성 인력과 똑같이 계산
            last_pay = w.get("last_pay_amount") if w.get("last_pay_full") is False else None
            if not w["active"] and end is None:
                no_end.add(w["name"])
            for d in days:
                lg = logs.get((wid, d))
                if lg is None and not w["active"] and end is None:
                    continue                            # 퇴사일 없는 예전 비활성 인력: 근무 기록 있는 날만
                res = labor_day(effective_on(rs, d, "effective_from"), lg, (wid, d) in offs, d, t, open_in_month(d),
                                end=end, last_pay=last_pay, start=w.get("start_date"))
                if res is None:
                    if lg is not None and effective_on(rs, d, "effective_from") is None:
                        nocontract.add(w["name"])
                    continue
                if res["kind"] == "missing" and d.replace(day=1) in wclosed:   # [P8-0c-2] 근무표 확정 = 실제 지급
                    unpaid.setdefault(w["name"], []).append(f"{d.month}/{d.day}")
                    continue
                a = effective_on(accs.get(wid, []), d, "start_date")
                # 인센티브와 같은 순서: 담당 지정 → 근무 기록의 그날 계정 → 고정 계정
                mid = owned.get((wid, d)) or (lg or {}).get("manager_id") or (a["manager_id"] if a else None)
                # [P8-a-24b] 시급제 지난 근무일 · 근무 기록 없음 + (노선 배송 없음 또는 그날 담당이 다른 사람) = 결근 추정 0원
                if res["kind"] == "missing" and mid is not None and ops.stops_ok and (
                        (d, int(mid)) not in act
                        or (asg.day(d).get(int(mid)) or {}).get("worker_id") not in (None, wid)):
                    absent.setdefault(w["name"], []).append(f"{d.month}/{d.day}")   # [P8-a-24]
                    continue
                c = cell(d, mid)
                actual = res["kind"] == "actual" or (res["kind"] == "monthly" and d <= t)   # [P8-0b-5d] 오늘 이후 월급 몫 = 예상
                c["labor" if actual else "labor_est"] += res["cost"]
                if cells_out:   # [P8-0b-2a] 비용 배분용 내역 — 금액 계산에는 영향 없음
                    rt = effective_on(rs, d, "effective_from") or {}
                    wdetail.setdefault((d, mid), []).append({
                        "worker_id": wid, "kind": res["kind"], "labor": int(res["cost"]), "ot": int(res["ot_pay"]),
                        "ride_along": bool((lg or {}).get("ride_along")), "vat_applied": bool(rt.get("vat_applied")),
                        "clock_in": _hm((lg or {}).get("clock_in")), "clock_out": _hm((lg or {}).get("clock_out")),
                        "end_mode": (lg or {}).get("end_mode") or rt.get("end_mode") or "return"})
                c["ot_expected"] += res["ot_pay"]
                if (effective_on(rs, d, "effective_from") or {}).get("vat_applied"):
                    add_vat_base(wid, d, mid, res["cost"])     # [S3-P2i] 연장 예상은 근무표처럼 제외                
                if res["kind"] == "missing":
                    missing.setdefault(w["name"], []).append(f"{d.month}/{d.day}")
                if mid is None:
                    no_acc[w["name"]] = no_acc.get(w["name"], 0) + res["cost"]
                    no_acc_days.setdefault(w["name"], []).append(d)                    
        for name, ds in missing.items():
            more = f" 외 {len(ds) - 5}일" if len(ds) > 5 else ""
            add("warn", f"{name}: 근무 기록 미입력 {len(ds)}일({', '.join(ds[:5])}{more}) — 계약 시간으로 예상 계산 "
                        "(입사 전 날짜면 인력 › 기본 정보의 입사일 확인)", link_month)
        for name, ds in absent.items():   # [P8-a-24]
            more = f" 외 {len(ds) - 5}일" if len(ds) > 5 else ""
            txt = ", ".join(ds[:5])
            add("info", f"{name}: 근무 기록 없고 본인 배송도 없는 지난 근무일 {len(ds)}일({txt}{more}) — 결근 추정 0원 "
                        "(근무했으면 근무 기록 입력 · 백업·대체 담당이 배송한 날이면 정상)", link_month)
        for name, ds in unpaid.items():   # [P8-0c-2]
            more = f" 외 {len(ds) - 5}일" if len(ds) > 5 else ""
            add("info", f"{name}: 근무 마감된 달 기록 없는 근무일 {len(ds)}일({', '.join(ds[:5])}{more}) — 근무표와 같게 0원 "
                        "(근무했으면 마감 해제 후 근무 기록 입력)", link_month)
        for name, amt in no_acc.items():
            ds = no_acc_days.get(name) or [frm]
            more = f" 외 {len(ds) - 5}일" if len(ds) > 5 else ""
            days_txt = ", ".join(f"{x.month}/{x.day}" for x in ds[:5]) + more
            add("warn", f"{name}: {days_txt} 그날 계정·고정 계정이 없어 인건비 {amt:,}원이 '{NO_ACCOUNT}'로 들어감 — "
                        "근무 기록 일일 입력에서 그날 계정 지정 (동승이면 동승한 계정 + 인센티브 담당 지정)",
                {"to": f"/ops/work?tab=day&date={ds[0].isoformat()}", "label": f"{ds[0].month}/{ds[0].day} 일일 입력"})
        for name in sorted(nocontract):
            add("warn", f"{name}: 계약 없는 날 근무 기록이 있어 그날 인건비 0원 — 계약 시작일 확인", link_workers)
        for name in sorted(no_end):
            add("warn", f"{name}: 비활성인데 퇴사일이 없어 근무 기록 있는 날만 계산 — 인력 화면에서 퇴사일을 넣으면 그 전 기간 인건비가 다시 잡힘",
                link_workers)
        ride_by: dict[str, int] = {}   # [S2-P4e-2c] 동승 안내 (담당·차량 판정 제외, 금액 영향 없음)
        for (wid, d), lg in logs.items():
            if lg.get("ride_along"):
                nm = next((w["name"] for w in workers if w["id"] == wid), f"인력 {wid}")
                ride_by[nm] = ride_by.get(nm, 0) + 1
        if ride_by:
            total = sum(ride_by.values())
            who = ", ".join(f"{n} {c}일" for n, c in sorted(ride_by.items(), key=lambda x: (-x[1], x[0])))
            add("info", f"동승 {total}일({who}) — 담당·차량 판정에서 제외됨(금액 영향 없음)", link_month)            
        if not any(r.get("pay_type") == "monthly" for rs in rates.values() for r in rs):
            add("info", "월급(정규직)으로 등록된 인력이 없어 정규직 인건비가 0원 — 인력 화면에서 정규직 등록 후 계약을 '월급'으로 입력",
                link_workers)
        timing["labor"] = round(time.perf_counter() - s, 2)

        # ---------- 차량비 (그날 그 차량을 배정받은 계정이 나눠 가짐) ----------
        s = time.perf_counter()
        expenses = dash_db.rows("""SELECT vehicle_id, category, expense_date, amount FROM vehicle_expenses
            WHERE deleted_at IS NULL AND expense_date BETWEEN :a AND :b""", p)
        deductible = {r["id"] for r in dash_db.rows("SELECT id FROM vehicles WHERE vat_deductible")}
        evs = {r["id"] for r in dash_db.rows("SELECT id FROM vehicles WHERE fuel_type = 'ev'")}   # [P8-a-6] 충전비 = fuel·fuel_est 중 전기차 몫 (참고 칸 fuel_ev)
        # [P8-a-24] asg · ops = 인건비 계산 앞에서 생성 ·   # [P8-0b-5] 차량비·유류비 = 그날 그 차로 실제 운행(경로·배송)한 계정만
        if not ops.stops_ok:
            add("warn", "운행일 판정: 운영 DB 배송 조회 실패 — 경로 기록만으로 판정 "
                        "(경로 없는 배송일의 차량비·유류비가 같은 달 다른 운행일로 옮겨질 수 있음)")
        # [S3-P2h-1b] 날짜별 계정 → 인력 → 차량 (인센티브 담당 판정과 같은 결과)
        vcost = vehicle_costs(periods, expenses, deductible, is_open, frm, to)
        loose = 0
        loose_by: dict[int, dict[date, int]] = {}   # [S3-P2l] 차량 → {일자: 계정 없는 금액}
        hold: dict[tuple[int, int, int, str], list[tuple[date, int]]] = {}   # [S3-P2l-2] 안 쓴 영업일 몫 → 같은 달 운행일로        
        for d in days:
            day_cost = vcost.get(d)
            if not day_cost:
                continue
            users = ops.users(d)
            for vid, amt in day_cost.items():
                if not users.get(vid):
                    hold.setdefault((vid, d.year, d.month, "vehicle"), []).append((d, amt))
                    continue
                for mid, share in split_even(amt, users[vid]).items():
                    cell(d, mid)["vehicle"] += share
                    
        # ---------- 유류비 (그달 영업일 배분 → 그날 차량 배정 계정에 균분. 마감 = 확정, 마감 전 = 입력분 예상) ----------
        from app.services.fuel_log_service import fuel_by_day   # 함수 안 import = 순환 import 방지
        fuel_days, fuel_closed = fuel_by_day(frm, to, is_open, deductible)
        fuel_open: set[tuple[int, int]] = set()
        for d, per_vid in fuel_days.items():
            key = "fuel" if (d.year, d.month) in fuel_closed else "fuel_est"
            if key == "fuel_est":
                fuel_open.add((d.year, d.month))
            users = ops.users(d)
            for vid, amt in per_vid.items():
                if not users.get(vid):
                    hold.setdefault((vid, d.year, d.month, key), []).append((d, amt))
                    continue
                for mid, share in split_even(amt, users[vid]).items():
                    cell(d, mid)[key] += share
                    if vid in evs:
                        cell(d, mid)["fuel_ev"] += share
        moved = 0
        for (vid, y, m, k), items in hold.items():
            used = [(x, u) for x in days if (x.year, x.month) == (y, m) for u in (ops.users(x).get(vid) or [])]
            if used:
                for (x, u), share in split_even(sum(a for _, a in items), used).items():
                    cell(x, u)[k] += share
                    if k != "vehicle" and vid in evs:
                        cell(x, u)["fuel_ev"] += share
                moved += sum(a for _, a in items)
                continue
            for x, a in items:
                cell(x, None)[k] += a
                if k != "vehicle" and vid in evs:
                    cell(x, None)["fuel_ev"] += a
                loose += a
                loose_by.setdefault(vid, {})[x] = loose_by.get(vid, {}).get(x, 0) + a
        if moved:
            add("info", f"차량 비용 {moved:,}원은 그날 그 차로 운행(경로·배송)한 계정이 없는 날의 금액. 같은 달 그 차가 실제 운행한 날의 계정에 나눠 반영. 물류비 합계는 변경 X")                    
        if fuel_open:
            months = ", ".join(f"{y}-{m:02d}" for y, m in sorted(fuel_open))
            add("info", f"유류비 미마감 {months} — 지금까지 입력한 주유 기록으로 예상 계산 (월 마감 후 확정)", link_vehicles)
        if loose:
            plates = {r["id"]: r["plate_no"] for r in dash_db.rows("SELECT id, plate_no FROM vehicles")}
            for vid, dd in sorted(loose_by.items(), key=lambda x: -sum(x[1].values())):
                ds = sorted(dd)
                more = f" 외 {len(ds) - 5}일" if len(ds) > 5 else ""
                txt = ", ".join(f"{x.month}/{x.day}" for x in ds[:5]) + more
                add("info", f"{plates.get(vid, f'차량 {vid}')}: {txt} 이 차를 쓴 계정이 없어 차량 비용 "
                            f"{sum(dd.values()):,}원이 '{NO_ACCOUNT}'로 들어감 — 그날 이 차의 차량 이력(인력 › 차량 이용)과 "
                            "그 인력의 담당 계정 확인", link_vehicles)

        timing["vehicle"] = round(time.perf_counter() - s, 2)

        # ---------- 참고: NCP 예상 유류비 · 직접 계산 (S3-P2b, 합계에 넣지 않음) ----------
        s = time.perf_counter()
        rf, rf_notes = route_fuel(frm, to, asg)
        for (d, mid), x in rf.items():
            c = cell(d, mid)
            c["route_m"] += x["route_m"]
            c["ncp_fuel"] += x["ncp"]
            c["calc_fuel"] += x["calc"]
            c["route_ms"] += x["route_ms"]            
        link_assign = {"to": "/settings/workers", "label": "인력 › 차량 이용"}   # [S3-P2l-3] 차량 판정 문제는 차량 이용 화면으로
        for n in rf_notes:
            if "판정되지 않아" in n:
                add("info", n, link_assign)
            elif n.startswith("자차"):
                add("info", n)                      # [S3-P2l-4] 조치할 것 없음 → 바로가기 없음
            else:
                add("info", n, link_vehicles if ("연비" in n or "충전" in n) else None)
        for n in asg.notes():
            add("info", n, link_assign)
        timing["route"] = round(time.perf_counter() - s, 2)        
        rev_views = f_rev.result()
        inc_rows = f_inc.result()

    # ---------- 매출 (하루 카드와 같은 계산) ----------
    # [P8-0b-8] 오늘까지 = 매출 관리와 같은 원천(판매된 모든 상품 행 · 노선 미연결 포함) → 물류비·매출 관리·분석 순매출 일치
    # 오늘 이후 = 하루 집계 접수 주문(참고). 매출 관리 값을 못 쓰는 날(저장 대기·실패)만 하루 집계 그대로
    sales_rev: dict = {}
    if frm <= t:
        from app.services import revenue_merge_calc as rm
        from app.services import sales_service          # 함수 안 import = 순환 import 방지
        try:
            cur = _timed(timing, "sales", lambda: sales_service.load(frm, min(to, t), now))
            if rm.usable(cur.get("failed")):
                skip = list(cur.get("pending") or []) + [f["date"] for f in cur.get("failed") or [] if f.get("date")]
                sales_rev = rm.by_day_manager(cur.get("stops") or [], skip)
                if skip:
                    add("warn", f"순매출: 매출 저장 대기·실패 {len(skip)}일은 하루 집계(주력 상품) 값 — 다시 조회하면 채워짐")
            else:
                add("warn", "순매출: 매출 관리 상품 행 조회 실패 — 하루 집계(주력 상품) 값으로 표시 (매출 관리와 다를 수 있음)")
        except Exception:  # noqa: BLE001
            logger.exception("물류비 순매출: 매출 관리 조회 실패 %s~%s", frm, to)
            add("warn", "순매출: 매출 관리 조회 실패 — 하루 집계(주력 상품) 값으로 표시 (매출 관리와 다를 수 있음)")
    unlinked = 0
    for v in rev_views:
        d = _d(v["date"])
        day_sales = sales_rev.get(d) if d <= t else None
        for m in v.get("managers") or []:
            mid = m.get("manager_id")
            if m.get("manager_name"):
                names[mid] = m["manager_name"]
            if d > t:
                cell(d, mid)["rev_order"] += int(m.get("net_revenue") or 0)   # [P8-0b-7] 오늘 이후 = 접수 주문(참고)
                cell(d, mid)["cancel_loss"] += int(m.get("cancel_loss") or 0)
            elif day_sales is None:
                cell(d, mid)["net_revenue"] += int(m.get("net_revenue") or 0)
                cell(d, mid)["cancel_loss"] += int(m.get("cancel_loss") or 0)
        for mid, x in (day_sales or {}).items():
            cell(d, mid)["net_revenue"] += x["net_revenue"]
            cell(d, mid)["cancel_loss"] += x["cancel_loss"]
            unlinked += x["unlinked"]
    if unlinked:
        add("info", f"노선 미연결 매출 {unlinked:,}원 — 배송 건에 안 붙은 주문(매출 관리 '노선 미연결'과 같음) → '{NO_ACCOUNT}' 줄에 포함")

    # ---------- 데일리 인센티브 · 특수 수당 (인센티브 화면 계산 그대로) ----------
    pending = 0
    for (d, mid), r in inc_rows.items():
        c = cell(d, mid)
        c["incentive"] += int(r["payable"] or 0)
        c["extras"] += int(r["extras"])
        amt = int(r["payable"] or 0) + int(r["extras"])
        if amt:
            wid = _owner(asg.ctx, d, mid)[0]               # [S3-P2i] 차량비와 같은 담당 판정
            rt = effective_on(rates.get(wid, []), d, "effective_from") if wid is not None else None
            if rt and rt.get("vat_applied"):
                add_vat_base(wid, d, mid, amt)        
        if r["status"] == "need_accounts" and int(r.get("stops") or 0) > 0 and d <= t:
            pending += 1
    if pending:
        add("warn", f"고객사 수 미입력 {pending}건(계정×일)은 데일리 인센티브 0원으로 계산됨 — 인센티브 > 일자별 입력",
            {"to": f"/finance/incentive?tab=month&month={ym}", "label": "인센티브 › 월 보드"})

    # ---------- [S3-P2i] 인력 부가세 (근무표 총지급액과 같은 기준, 사람·월마다 반올림 1회) ----------
    vat_total = 0
    for parts in vbase.values():
        for (d, mid), v in vat_split(parts).items():
            cell(d, mid)["vat"] += v
            vat_total += v
    if vat_total:
        add("info", f"부가세 {vat_total:,}원 — 계약에 '부가세 적용'인 인력의 인건비(예상 포함)+데일리 인센티브+특수 수당 × 10% "
                    "(근무표 총지급액과 같은 기준 · 연장 예상 제외 · 사람·월마다 반올림)")

    # ---------- [P8-0b-5d] 확인: 휴무일 운행 · 운행했지만 그달 주유 기록 없는 차량 (금액 영향 없음) ----------
    run_off = sorted(d for d in ops.by_day if d <= t and not is_open(d))
    if run_off:
        add("warn", "휴무일 운행 " + ", ".join(f"{d.month}/{d.day}" for d in run_off) + " — 영업일 설정에서 그날을 '영업'으로 지정해야 "
                    "월급·차량 기간 비용이 그날에도 나뉨 (지정 전: 그날 월급 몫 0원 · 유류비는 운행 기준이라 이미 반영)")
    # ---------- [P8-0b-6] 유류비 예상(마감 전 달) · 추정(마감된 달) — 물류비 합계에 넣지 않는 별도 칸 ----------
    # 추정 fuel_proxy = 마감됐는데 주유 기록 없는 회사 차량(전기차 = 회사 충전 시설로 봄) 운행일 경로 × NAVER 유류비 → 추적 안 된 비용
    # 예상 fuel_plan = 마감 전 달 차량별 한 달 예상(지금까지 + 남은 영업일) − 입력한 주유 기록 → 이대로 가면
    # 화면 '예상·추정 포함'에서만 더함. cost_total · 비용 배분 · 분석 숫자는 그대로 (규칙 = fuel_est_calc)
    from app.services import fuel_est_calc as fe          # 함수 안 import = 순환 import 방지
    from app.services.fuel_log_service import log_cost
    rec_amt: dict[tuple[int, int, int], int] = {}
    for lg in dash_db.rows("""SELECT vehicle_id, fuel_date, total_amount, supply_amount FROM fuel_logs
            WHERE deleted_at IS NULL AND fuel_date BETWEEN :a AND :b""", {"a": frm.replace(day=1), "b": month_days(to)[-1]}):
        k = (int(lg["vehicle_id"]), lg["fuel_date"].year, lg["fuel_date"].month)
        rec_amt[k] = rec_amt.get(k, 0) + int(log_cost(lg, lg["vehicle_id"] in deductible))
    vinfo = {int(v["id"]): v for v in dash_db.rows("SELECT id, plate_no, fuel_type FROM vehicles")}
    fuel_tag: dict[int | None, list[str]] = {}

    def tag(mid, s: str) -> None:
        lst = fuel_tag.setdefault(mid, [])
        if s not in lst:
            lst.append(s)

    for y, mo in sorted({(d.year, d.month) for d in days}):
        mf = date(y, mo, 1)
        mt = month_days(mf)[-1]
        closed = (y, mo) in fuel_closed
        if closed or (frm <= mf and mt <= to):
            o_m, r_m = ops, rf                      # 추정 = 날짜별 값 → 조회 기간 것으로 충분
        else:                                       # 마감 전 달 일부 조회 = 한 달 예상을 위해 그달 전체
            a_m = Assign(mf, mt)
            o_m = Operated(mf, mt, a_m)
            r_m, _ = route_fuel(mf, mt, a_m)
        ncp = {(d, int(m)): int(x["ncp"] or 0) for (d, m), x in r_m.items() if (d.year, d.month) == (y, mo)}
        run = fe.run_days({d: per for d, per in o_m.by_day.items() if (d.year, d.month) == (y, mo)}, ncp, t)
        opened = [x for x in month_days(mf) if is_open(x)]
        past_open = sum(1 for x in opened if x <= t)
        fut_open = [x for x in opened if x > t]
        for (vid, _, _), rv in sorted(run.items()):
            v = vinfo.get(vid) or {}
            nm = v.get("plate_no") or f"차량 {vid}"
            ev = v.get("fuel_type") == "ev"
            rec = rec_amt.get((vid, y, mo), 0)
            fill = (f" · 경로 없는 운행 {rv['days'] - rv['routed']}일 = 하루 평균 {rv['avg']:,}원"
                    if rv["routed"] < rv["days"] else "")
            if closed:
                if rec:
                    continue
                vals, key = rv["cells"], "fuel_proxy"
                amt = sum(vals.values())
                kind = "회사 충전 추정" if ev else "주유 기록 없음 추정"
                add("info" if ev else "warn",
                    f"유류비 추정 {y}-{mo:02d} {nm}: 마감됐는데 주유 기록 없음 · 운행 {rv['days']}일 → 추적 안 된 유류비 {amt:,}원 ("
                    + ("거리 ÷ 전비 × 충전 단가, 회사 충전 시설 이용으로 봄" if ev else "NAVER 유류비, 기록 누락이면 주유 기록 입력")
                    + f"{fill}) — 물류비 합계 미포함", link_vehicles)
            else:
                plan = fe.project(rv, fut_open, past_open)
                vals, ptotal = fe.top_up(plan, rec)
                key, kind = "fuel_plan", "유류비 예상"
                amt = sum(vals.values())
                add("info", f"유류비 예상 {y}-{mo:02d} {nm}: 한 달 예상 {ptotal:,}원 (운행 {rv['days']}일 {sum(rv['cells'].values()):,}원 "
                            f"+ 남은 영업일 {len(fut_open)}일 × 운행 비율 × 하루 평균 {rv['avg']:,}원{fill}) − 입력한 주유 기록 {rec:,}원 "
                            f"= 예상 추가 {amt:,}원 — 물류비 합계 미포함")
            for (d, mid), x in vals.items():
                if x and frm <= d <= to:
                    cell(d, mid)[key] += x
            for (_, mid) in rv["cells"]:
                tag(mid, kind)
    for d, mid in ops.no_vehicle:
        if d <= t:
            tag(int(mid), "자차" if (asg.day(d).get(mid) or {}).get("basis") == "own" else "차량 미판정")

    # ---------- 조립 ----------
    mgrs = _managers()
    # [S3-P2m] 고정 담당자 휴무인데 그 계정에 배송 있음 → 추가/대체 담당 지정 필요 (금액 계산 영향 없음)
    wname = {int(w["id"]): w["name"] for w in workers}
    for o in asg.off_days():
        d, mid = o["date"], o["manager_id"]
        who = ", ".join(wname.get(w, f"인력 {w}") for w in o["worker_ids"])
        acc_name = (mgrs.get(mid) or {}).get("name") or names.get(mid) or f"계정 {mid}"
        add("warn", f"{d.month}/{d.day} {acc_name}: 고정 담당 {who} 휴무인데 배송 있음 — 실제 배송한 사람을 "
                    "추가 담당(본인 노선도 함) 또는 대체 담당으로 지정 (지정 전까지 담당 미확인 · 차량 미판정 · 인센티브 미배정)",
            {"to": f"/finance/incentive?tab=day&date={d.isoformat()}", "label": f"{d.month}/{d.day} 인센티브 일자별 입력"})    
    accounts: dict[int | None, dict] = {}
    by_day = {d: _blank() for d in days}
    future: dict[int | None, dict] = {}
    for (d, mid), c in cells.items():
        acc = accounts.setdefault(mid, {"manager_id": mid, **_blank()})
        for k, v in c.items():
            acc[k] += v
            by_day[d][k] += v
        if d > t:   # [P8-0b-6] 오늘 이후 날짜 몫
            fu = future.setdefault(mid, {k: 0 for k in FUTURE_KEYS})
            for k in FUTURE_KEYS:
                fu[k] += int(c.get(k) or 0)
    rows = []
    for mid, acc in accounts.items():
        name = NO_ACCOUNT if mid is None else ((mgrs.get(mid) or {}).get("name") or names.get(mid) or f"계정 {mid}")
        rows.append(_finish({**acc, "manager_name": name, "fuel_tags": fuel_tag.get(mid), "future": future.get(mid)}))   # [P8-0b-6]
    rows.sort(key=lambda x: (x["manager_id"] is None, -x["net_revenue"]))
    totals = _finish({k: sum(r[k] for r in rows) for k in ("net_revenue", "rev_order") + COST_KEYS + REF_KEYS})
    totals["future"] = {k: sum((r.get("future") or {}).get(k, 0) for r in rows) for k in FUTURE_KEYS}   # [P8-0b-6]
    if totals["cancel_loss"]:
        add("info", f"배송 취소로 받지 못한 매출 {totals['cancel_loss']:,}원 — 순매출에서 이미 빠져 이익에 반영됨 (물류비 합계에는 넣지 않음)")    
    # [P8-b-1e-4b] 석식 상품 매출이 중식 배송 기록에 포함된 금액 — 표시 전용 (금액·합계·저장 불변, 스냅샷 저장 때 생략)
    if not cells_out:
        from app.services import analysis_basis   # 함수 안 import = 기존 방식
        din = analysis_basis.dinner_in(frm, min(to, t))
        if din and din["total"]:
            for r in rows:
                v = din["by_mgr"].get(-1 if r["manager_id"] is None else int(r["manager_id"]), 0)
                if v:
                    r["dinner_in"] = v
            add("warn" if din["post"] else "info",
                analysis_basis.bc.dinner_text(din) + " · 계정 태그 '석식 포함' = 상품 행(fact_sale_line) 기준 참고값")
    if totals["labor_est"]:
        add("info", f"인건비 중 {totals['labor_est']:,}원은 예상 금액 (근무 기록 없는 날 · 오늘 이후 월급 몫·계약 시간)", link_month)
    # ---------- [P8-0b-7] 순매출 예상 (오늘 이후 영업일 · 요일별 최근 실적) — 화면 '예상 포함' 전용, 합계·저장 영향 없음 ----------
    from app.services import revenue_plan_calc as rp   # 함수 안 import = 기존 방식
    fut_open = [d for d in days if d > t and is_open(d)]
    rev_plan = {"by_day": {}, "total": 0, "basis": [], "samples": 0, "window": None}
    if fut_open:
        w0 = t - timedelta(days=rp.WINDOW_DAYS - 1)
        src = list(rev_views)
        if w0 < frm:
            try:
                src += _views(w0, min(frm - timedelta(days=1), t), now)
            except Exception:  # noqa: BLE001 - 예상만 못 만듦
                logger.exception("순매출 예상: 이전 기간 매출 조회 실패")
        open_w = calendar_service.open_checker(w0, t)
        actual = {}
        for v in src:
            d = _d(v["date"])
            if w0 <= d <= t and not v.get("estimated") and open_w(d):
                actual[d] = int((v.get("summary") or {}).get("net_revenue") or 0)
        rev_plan = rp.plan(actual, fut_open, t)
        rev_plan["window"] = [w0.isoformat(), t.isoformat()]
    fuel_months = [{"month": f"{y}-{mo:02d}", "closed": (y, mo) in fuel_closed}
                   for y, mo in sorted({(d.year, d.month) for d in days})]
    timing["total"] = round(time.perf_counter() - started, 2)
    logger.info("cost_view %s~%s %d일 %s", frm, to, len(days), timing)
    out = {"from": frm.isoformat(), "to": to.isoformat(), "days": len(days), "today": t.isoformat(),
            "open_days": sum(1 for d in days if is_open(d)), "timing": timing,
            "accounts": rows,
            "by_day": [{"date": d.isoformat(), **_finish(v), "open": bool(is_open(d)), "day_note": day_note(d, bool(is_open(d)))}
                       for d, v in sorted(by_day.items())],   # [P8-0b-5a] 휴무일 표시
            "totals": totals, "issues": issues, "rev_plan": rev_plan, "fuel_months": fuel_months}
    if cells_out:   # [P8-0a] 날짜 × 계정 (스냅샷 저장용 · 화면 응답에는 넣지 않음)
        def _nm(mid):
            return NO_ACCOUNT if mid is None else ((mgrs.get(mid) or {}).get("name") or names.get(mid) or f"계정 {mid}")
        out["cells"] = [{"date": d.isoformat(), "manager_id": mid, "manager_name": _nm(mid), "workers": wdetail.get((d, mid), []), **_finish(c)}
                        for (d, mid), c in sorted(cells.items(), key=lambda kv: (kv[0][0], kv[0][1] is None, kv[0][1] or 0))]
    return out
