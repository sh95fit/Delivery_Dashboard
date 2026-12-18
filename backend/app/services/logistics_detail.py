"""[P8-0b-5e] 물류비 상세 — 차트 막대(하루·주·월) 클릭 → 계정별 인력·차량·거리·시간·비용 + 유류비 0원 원인.

- 금액 = cost_view(화면과 같은 조회 기간, cells_out=True)의 칸 중 선택 구간만 모음 → 위 표·차트와 같은 숫자
  (차량비·유류비는 조회 기간 안 운행일로 재배분되므로 선택 구간만 다시 계산하면 숫자가 달라짐)
- 차량 판정 = Assign.day (인센티브 담당 판정과 같음) · 운행 = operating_days.Operated (경로 또는 배송)
"""
from __future__ import annotations

from datetime import date, timedelta

from app.services import dash_db
from app.services import logistics_service as ls
from app.services.assign_service import Assign
from app.services.logistics_calc import month_days
from app.services.operating_days import Operated

BASIS = {"company": "회사 차량", "day": "그날 예외", "own": "자차", "none": "차량 없음", "unknown": "차량 미판정"}
SUM_KEYS = ("net_revenue",) + ls.COST_KEYS + ls.REF_KEYS
SQL_FUELED = """SELECT DISTINCT vehicle_id, EXTRACT(YEAR FROM fuel_date) AS y, EXTRACT(MONTH FROM fuel_date) AS m
FROM fuel_logs WHERE deleted_at IS NULL AND fuel_date BETWEEN :a AND :b"""
SQL_CLOSED = "SELECT close_month FROM fuel_closings WHERE released_at IS NULL AND close_month BETWEEN :a AND :b"


def fuel_reason(info: dict | None, has_fuel: bool, plate: str | None) -> tuple[str, str]:
    """운행한 (날짜, 계정) 하나 → (원인 문구, level). level = ok(배분됨) / warn(확인 필요) / info(0원이 정상)."""
    info = info or {}
    vid, basis, wid = info.get("vehicle_id"), info.get("basis") or "unknown", info.get("worker_id")
    if vid:
        nm = plate or f"차량 {vid}"
        return (f"{nm} 유류비 배분", "ok") if has_fuel else (f"{nm} 그달 주유 기록 없음 → 기록 0원 (예상·추정 칸 참고)", "warn")
    if wid is None:
        return ("담당 인력 없음 → 차량 미판정 (인센티브 일자별 담당 지정)", "warn")
    if basis == "own":
        return ("자차 → 유류비 없음 (인건비에 포함)", "info")
    if basis in ("none", "day"):
        return ("차량 없음으로 지정", "info")
    return ("차량 이용 이력 없음 → 차량 미판정 (인력 › 차량 이용)", "warn")


def detail(frm: date, to: date, d1: date, d2: date) -> dict:
    if not (frm <= d1 <= d2 <= to):
        raise ValueError("상세 구간이 조회 기간 밖입니다")
    view = ls.cost_view(frm, to, cells_out=True)
    t = date.fromisoformat(view["today"])
    wname = {int(r["id"]): r["name"] for r in dash_db.rows("SELECT id, name FROM workers WHERE deleted_at IS NULL")}
    plates = {int(r["id"]): r["plate_no"] for r in dash_db.rows("SELECT id, plate_no FROM vehicles")}
    aname = {a["manager_id"]: a["manager_name"] for a in view["accounts"]}
    p = {"a": d1.replace(day=1), "b": month_days(d2)[-1]}
    fueled = {(int(r["vehicle_id"]), int(r["y"]), int(r["m"])) for r in dash_db.rows(SQL_FUELED, p)}
    closed = {(r["close_month"].year, r["close_month"].month) for r in dash_db.rows(SQL_CLOSED, p)}

    rows: dict = {}

    def row(mid):
        return rows.setdefault(mid, {"manager_id": mid, "manager_name": aname.get(mid) or (ls.NO_ACCOUNT if mid is None else f"계정 {mid}"),
                                     **{k: 0 for k in SUM_KEYS}, "_w": set(), "_v": {}, "_r": {}, "_f": {}, "days": 0})

    # 1) 금액 = 화면 칸 그대로
    for c in view.get("cells") or []:
        d = date.fromisoformat(c["date"])
        if not (d1 <= d <= d2):
            continue
        r = row(c["manager_id"])
        for k in SUM_KEYS:
            r[k] += int(c.get(k) or 0)
        if d > t:   # [P8-0b-7] 오늘 이후 날짜 몫 (화면 기록·추정 보기에서 뺌)
            for k in ls.COST_KEYS + ("fuel_plan",):
                r["_f"][k] = r["_f"].get(k, 0) + int(c.get(k) or 0)
        for w in c.get("workers") or []:
            nm = wname.get(int(w["worker_id"]), f"인력 {w['worker_id']}")
            r["_w"].add(nm + (" (동승)" if w.get("ride_along") else ""))

    # 2) 운행한 (날짜, 계정) → 차량 판정 · 유류비 원인
    asg = Assign(d1, d2)
    ops = Operated(d1, d2, asg)
    active = {(d, m) for d, per in ops.by_day.items() for ms in per.values() for m in ms} | set(ops.no_vehicle)
    for d, mid in sorted(active, key=lambda x: (x[0], x[1])):
        if d > t or not (d1 <= d <= d2):
            continue
        r = row(mid)
        r["days"] += 1
        info = asg.day(d).get(int(mid))
        if info and info.get("worker_id") is not None:
            r["_w"].add(wname.get(int(info["worker_id"]), f"인력 {info['worker_id']}"))
        vid = (info or {}).get("vehicle_id")
        basis = (info or {}).get("basis") or "unknown"
        vlabel = f"{plates.get(int(vid)) or f'차량 {vid}'} · {BASIS.get(basis, basis)}" if vid else BASIS.get(basis, basis)
        r["_v"][vlabel] = r["_v"].get(vlabel, 0) + 1
        text, level = fuel_reason(info, bool(vid) and (int(vid), d.year, d.month) in fueled, plates.get(int(vid)) if vid else None)
        key = (text, level)
        r["_r"][key] = r["_r"].get(key, 0) + 1

    out = []
    for mid, r in rows.items():
        fin = ls._finish({k: r[k] for k in SUM_KEYS})
        out.append({**fin, "manager_id": mid, "manager_name": r["manager_name"], "days": r["days"], "future": r["_f"],
                    "workers": sorted(r["_w"]),
                    "vehicles": [{"label": k, "days": v} for k, v in sorted(r["_v"].items(), key=lambda x: -x[1])],
                    "reasons": [{"text": k[0], "level": k[1], "days": v}
                                for k, v in sorted(r["_r"].items(), key=lambda x: ({"warn": 0, "info": 1, "ok": 2}[x[0][1]], -x[1]))]})
    out.sort(key=lambda x: (x["manager_id"] is None, -x["cost_total"]))
    bar = sum(int(b["cost_total"]) for b in view["by_day"] if d1.isoformat() <= b["date"] <= d2.isoformat())
    total = sum(int(x["cost_total"]) for x in out)
    months, cur = [], d1.replace(day=1)
    while cur <= d2:
        ym = (cur.year, cur.month)
        has = any((y, m) == ym for _, y, m in fueled)
        months.append({"month": f"{cur.year}-{cur.month:02d}",
                       "state": "확정 (마감)" if ym in closed else ("마감 전 — 입력분으로 예상" if has else "주유 기록 없음 (미입력)")})
        cur = month_days(cur)[-1] + timedelta(days=1)
    return {"d1": d1.isoformat(), "d2": d2.isoformat(), "today": view["today"], "rows": out,
            "total": total, "bar_total": bar, "match": total == bar, "fuel_months": months,
            "stops_ok": ops.stops_ok}
# END logistics_detail.py
