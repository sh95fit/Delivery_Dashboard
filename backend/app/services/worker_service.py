"""S2-P0b 인력(사람) 마스터: 기본 정보 · 계약 조건 이력 · 고정 계정 이력 (dash_db).
운영 계정(manager)은 이름·색 표시용으로만 읽는다 (운영 DB 장애여도 화면은 열림).
insert_rate / check_account / insert_account 는 일괄 등록(worker_import)과 공용."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from app.database import get_dash_engine
from app.services import dash_db
from app.services.assign_calc import DAY_REASON_LABEL, MODE_LABEL, handover_cuts, overlaps
from app.services.cost_calc import latest_by
from app.services.manager_service import _hm, _iso, _rds_managers, today
from app.services.worker_calc import check_rate, day_calc
from app.services.worker_vehicle_service import recheck as recheck_vehicles
from app.services.worklog_calc import lock_end


SQL_RATES = "SELECT * FROM worker_pay_rates WHERE deleted_at IS NULL"
SQL_ACCOUNTS = "SELECT * FROM worker_accounts WHERE deleted_at IS NULL"
# [S3-P2h-3b-1] 인력 목록 '고정 차량' = 오늘 기준 차량 이용 이력 행, '오늘 대체' = 오늘 그날 예외
SQL_VEH = """
SELECT h.worker_id, h.start_date, h.mode, h.vehicle_id, v.plate_no
FROM worker_vehicles h LEFT JOIN vehicles v ON v.id = h.vehicle_id
WHERE h.deleted_at IS NULL
"""
SQL_VEH_DAY = """
SELECT d.worker_id, d.vehicle_id, d.reason, v.plate_no
FROM worker_vehicle_days d LEFT JOIN vehicles v ON v.id = d.vehicle_id
WHERE d.deleted_at IS NULL AND d.work_date = :d
"""

def _managers() -> dict[int, dict]:
    try:
        return {m["manager_id"]: m for m in _rds_managers()}
    except Exception:  # noqa: BLE001
        return {}


def check_unlocked(conn, d, what: str) -> None:
    """마감된 마지막 달 말일 이전에 시작하는 이력은 추가·수정·삭제 불가 (마감된 달 금액이 바뀌므로)."""
    if isinstance(d, str):
        d = date.fromisoformat(d)
    end = lock_end([r[0] for r in conn.execute(
        text("SELECT month FROM month_closings WHERE reopened_at IS NULL")).fetchall()])
    if end is not None and d <= end:
        raise ValueError(f"{end.year}년 {end.month}월까지 마감되어 {d} 시작 {what}은 추가·수정·삭제할 수 없습니다. "
                         f"{end + timedelta(days=1)} 이후 시작으로 새로 추가하거나, 근무 기록 > 월 표 > 마감 관리에서 해제 후 수정하세요")


def rate_out(r: dict) -> dict:
    pt = r["pay_type"]
    amount = int(r["amount"] or 0)
    d = day_calc(r.get("work_start"), r.get("work_end"), break_min=int(r.get("break_min") or 0),
                 break_paid=bool(r.get("break_paid")), work_start=None, work_end=None)
    return {
        "id": r["id"], "effective_from": _iso(r["effective_from"]), "pay_type": pt, "amount": amount,
        "vat_applied": bool(r.get("vat_applied")),
        "work_start": _hm(r.get("work_start")), "work_end": _hm(r.get("work_end")),
        "break_min": int(r.get("break_min") or 0), "break_paid": bool(r.get("break_paid")),
        "work_days": 31 if r.get("work_days") is None else int(r["work_days"]),        
        "ot_unit_min": int(r.get("ot_unit_min") or 0), "ot_unit_amount": int(r.get("ot_unit_amount") or 0),
        "paid_min": d["paid"],
        "daily_base": (amount * d["paid"] + 30) // 60 if pt == "hourly" else None,
        "memo": r.get("memo"), "created_by": r.get("created_by"),
        "end_mode": r.get("end_mode") or "return",   # [P8-0b-1b]
    }


def account_out(a: dict, mgrs: dict[int, dict]) -> dict:
    mid = a["manager_id"]
    m = mgrs.get(mid) if mid is not None else None
    return {"id": a["id"], "manager_id": mid, "start_date": _iso(a["start_date"]),
            "manager_name": (m or {}).get("name"), "manager_color": (m or {}).get("color"),
            "created_by": a.get("created_by")}


def vehicle_now_out(h: dict) -> dict:
    return {"mode": h["mode"], "mode_label": MODE_LABEL.get(h["mode"], h["mode"]),
            "vehicle_id": h["vehicle_id"], "plate_no": h["plate_no"], "start_date": _iso(h["start_date"])}


def vehicle_day_out(r: dict) -> dict:
    return {"vehicle_id": r["vehicle_id"], "plate_no": r["plate_no"],
            "reason": r["reason"], "reason_label": DAY_REASON_LABEL.get(r["reason"], r["reason"])}


def list_workers() -> list[dict]:
    d = today()
    mgrs = _managers()
    ws = dash_db.rows("SELECT * FROM workers WHERE deleted_at IS NULL ORDER BY id")
    rates = latest_by(dash_db.rows(SQL_RATES), "worker_id", "effective_from", d)
    accs = latest_by(dash_db.rows(SQL_ACCOUNTS), "worker_id", "start_date", d)
    vehs = latest_by(dash_db.rows(SQL_VEH), "worker_id", "start_date", d)
    vdays = {int(r["worker_id"]): r for r in dash_db.rows(SQL_VEH_DAY, {"d": d})}
    out = []
    for w in ws:
        wid = w["id"]
        a = accs.get(wid)
        out.append({
            "id": wid, "name": w["name"], "income_type": w["income_type"], "active": bool(w["active"]),
            "memo": w.get("memo"), "legacy_manager_id": w.get("legacy_manager_id"),
            "backup_manager": bool(w.get("backup_manager")),   # [P8-a-21]
            "start_date": _iso(w.get("start_date")),            
            "end_date": _iso(w.get("end_date")), "last_pay_full": w.get("last_pay_full") is not False,
            "last_pay_amount": w.get("last_pay_amount"),
            "updated_at": _iso(w.get("updated_at")), "updated_by": w.get("updated_by"),
            "rate": rate_out(rates[wid]) if wid in rates else None,
            "account": account_out(a, mgrs) if a and a["manager_id"] is not None else None,
            "vehicle": vehicle_now_out(vehs[wid]) if wid in vehs else None,
            "vehicle_day": vehicle_day_out(vdays[wid]) if wid in vdays else None,            
        })
    return out


def worker_detail(wid: int) -> dict:
    mgrs = _managers()
    rates = dash_db.rows(SQL_RATES + " AND worker_id = :w ORDER BY effective_from DESC", {"w": wid})
    accs = dash_db.rows(SQL_ACCOUNTS + " AND worker_id = :w ORDER BY start_date DESC", {"w": wid})
    return {"rates": [rate_out(r) for r in rates], "accounts": [account_out(a, mgrs) for a in accs]}


def save_worker(wid: int | None, name: str, income_type: str, active: bool, memo: str | None, email: str,
                end_date: date | None = None, last_pay_full: bool = True, last_pay_amount: int | None = None,
                start_date: date | None = None) -> int:
    """[S2-P0c] 비활성(퇴사·중단)이면 퇴사일 필수 → 물류비 인건비는 퇴사일까지 그대로 계산.
    정규직 마지막 달: 월급 그대로(last_pay_full) 또는 지급액(last_pay_amount)을 퇴사일까지 영업일로 나눔."""
    name = (name or "").strip()
    if not name:
        raise ValueError("이름을 입력하세요")
    if active:
        end_date, last_pay_full, last_pay_amount = None, True, None
    else:
        if end_date is None:
            raise ValueError("비활성(퇴사·중단)으로 바꾸려면 퇴사일을 입력하세요 — 퇴사일까지의 물류비 이력은 그대로 남습니다")
        if income_type != "regular" or last_pay_full:
            last_pay_full, last_pay_amount = True, None
        elif last_pay_amount is None:
            raise ValueError("마지막 달 지급액을 입력하세요 (월급 그대로면 '월급 그대로 지급'을 체크)")
    if start_date is not None and end_date is not None and end_date < start_date:
        raise ValueError("퇴사일이 입사일보다 빠릅니다")        
    with get_dash_engine().begin() as conn:
        dup = conn.execute(text(
            "SELECT 1 FROM workers WHERE name = :n AND deleted_at IS NULL AND id <> :w"
        ), {"n": name, "w": wid or 0}).fetchone()
        if dup:
            raise ValueError("같은 이름의 인력이 이미 있습니다. 동명이인은 '김민수B'처럼 구분해 입력하세요")
        p = {"n": name, "t": income_type, "a": active, "m": memo, "e": email,
             "ed": end_date, "lf": last_pay_full, "la": last_pay_amount, "sd": start_date}
        if wid is None:
            return int(conn.execute(text("""
                INSERT INTO workers (name, income_type, active, memo, start_date, end_date, last_pay_full,
                                     last_pay_amount, created_by, updated_by)
                VALUES (:n, :t, :a, :m, :sd, :ed, :lf, :la, :e, :e) RETURNING id
            """), p).scalar_one())
        old_end = conn.execute(text("SELECT end_date FROM workers WHERE id = :w AND deleted_at IS NULL"),
                               {"w": wid}).scalar()            
        res = conn.execute(text("""
            UPDATE workers SET name = :n, income_type = :t, active = :a, memo = :m,
                   start_date = :sd, end_date = :ed, last_pay_full = :lf, last_pay_amount = :la,
                   updated_by = :e, updated_at = NOW()
            WHERE id = :w AND deleted_at IS NULL
        """), {**p, "w": wid})
        if res.rowcount == 0:
            raise ValueError("인력을 찾을 수 없습니다")
        if old_end != end_date:     # [S3-P2h-3e] 퇴사일이 바뀌면 계정·차량 기간이 바뀜 → 겹침 다시 검사 (실패 시 저장 안 됨)
            check_account(conn, wid, None, None)
            recheck_vehicles(conn)
        return wid

def insert_rate(conn, wid: int, r: dict, email: str) -> int:
    """check_rate를 통과한 값 r 저장. 같은 적용 시작일이 있으면 ValueError."""
    check_unlocked(conn, r["effective_from"], "계약 조건")    
    dup = conn.execute(text("""
        SELECT 1 FROM worker_pay_rates
        WHERE worker_id = :w AND effective_from = :f AND deleted_at IS NULL
    """), {"w": wid, "f": r["effective_from"]}).fetchone()
    if dup:
        raise ValueError("같은 적용 시작일의 계약 조건이 이미 있습니다. 기존 행을 삭제한 뒤 입력하세요")
    return int(conn.execute(text("""
        INSERT INTO worker_pay_rates
            (worker_id, effective_from, pay_type, amount, vat_applied, work_start, work_end,
             break_min, break_paid, ot_unit_min, ot_unit_amount, work_days, memo, created_by, end_mode)
        VALUES (:w, :f, :t, :a, :v, :ws, :we, :bm, :bp, :um, :ua, :wd, :memo, :e, :em) RETURNING id
    """), {"w": wid, "f": r["effective_from"], "t": r["pay_type"], "a": r["amount"],
           "v": r["vat_applied"], "ws": r.get("work_start"), "we": r.get("work_end"),
           "bm": r["break_min"], "bp": r["break_paid"], "um": r["ot_unit_min"],
           "ua": r["ot_unit_amount"], "wd": r.get("work_days", 31), "memo": r.get("memo"), "e": email,
           "em": r.get("end_mode") or "return"}).scalar_one())


def add_rate(wid: int, body: dict, email: str) -> int:
    with get_dash_engine().begin() as conn:
        w = conn.execute(text("SELECT income_type FROM workers WHERE id = :w AND deleted_at IS NULL"),
                         {"w": wid}).fetchone()
        if not w:
            raise ValueError("인력을 찾을 수 없습니다")
        return insert_rate(conn, wid, check_rate(w[0], body), email)


# ---------- [S3-P2h-3e] 고정 계정 기간 검사 (차량 이용 이력과 같은 규칙) ----------
SQL_ACC_ALL = "SELECT id, worker_id, manager_id, start_date FROM worker_accounts WHERE deleted_at IS NULL"


def worker_ends(conn) -> dict[int, date]:
    """{인력: 퇴사일} — 퇴사일이 있으면 그 사람의 이력은 퇴사일에서 끝남 (활성·비활성 상관없음)."""
    return {int(r[0]): r[1] for r in conn.execute(text(
        "SELECT id, end_date FROM workers WHERE deleted_at IS NULL AND end_date IS NOT NULL")).fetchall()}


def _acc_rows(conn, skip_id: int | None, new_row: dict | None) -> list[dict]:
    """저장 후 상태의 고정 계정 이력: skip_id 행 빼고, 같은 사람·같은 시작일 행은 new_row로 바뀌므로 뺌 (insert_account와 같은 방식)."""
    out = []
    for r in conn.execute(text(SQL_ACC_ALL)).mappings().all():
        if r["id"] == skip_id:
            continue
        if new_row is not None and r["worker_id"] == new_row["worker_id"] and r["start_date"] == new_row["start_date"]:
            continue
        out.append(dict(r))
    return out


def _acc_label(mid: int) -> str:
    m = _managers().get(mid)
    return (m or {}).get("name") or f"계정 #{mid}"


def _worker_name(conn, wid: int) -> str:
    return conn.execute(text("SELECT name FROM workers WHERE id = :w"), {"w": wid}).scalar() or f"#{wid}"


def account_cuts(conn, skip_id: int | None, new_row: dict) -> list[dict]:
    """새 고정 계정 행 때문에 끊기는 다른 사람의 앞선 기간 (assign_calc.handover_cuts)."""
    if new_row.get("manager_id") is None:
        return []
    return handover_cuts(_acc_rows(conn, skip_id, new_row), worker_ends(conn), "manager_id", new_row)


def check_account(conn, wid: int, skip_id: int | None, new_row: dict | None, cuts: list[dict] | None = None) -> None:
    """저장 후 상태에서 같은 계정을 두 사람이 겹치는 기간에 고정 사용하면 거절.
    wid가 낀 겹침만 봄 → 예전 데이터의 다른 사람끼리 겹침이 관계없는 저장을 막지 않음.
    cuts = 같이 저장할 앞사람 '계정 없음' 행 (account_cuts 결과)."""
    rows = _acc_rows(conn, skip_id, new_row)
    rows += [{"id": None, "worker_id": c["worker_id"], "manager_id": None, "start_date": c["cut_on"]} for c in cuts or []]
    if new_row is not None:
        rows.append(new_row)
    bad = overlaps(rows, worker_ends(conn), "manager_id", wid)
    if not bad:
        return
    c = bad[0]
    a, b = c["first"], c["second"]
    na, nb = _worker_name(conn, a["worker_id"]), _worker_name(conn, b["worker_id"])
    acc = _acc_label(c["value"])
    d = c["from"]
    if a["start"] == b["start"]:
        raise ValueError(f"'{acc}' 계정을 같은 날({d}) '{na}'님과 '{nb}'님이 함께 고정 사용으로 시작합니다. 한 사람의 시작일을 바꾸세요")
    raise ValueError(
        f"'{acc}' 계정 고정 사용이 {d}부터 '{na}'님({a['start']} ~ {a['end'] or ''})과 "
        f"'{nb}'님({b['start']} ~ {b['end'] or ''}) 사이에 겹칩니다. '{na}'님에게 {d} 시작 계정 이력(다른 계정·계정 없음)을 추가하세요 "
        "(새로 시작하는 사람 쪽에서 저장하면 앞사람 기간을 끊을지 묻습니다 · 하루만 바뀌는 경우는 근무 입력의 일 단위 예외)")


def account_cut_preview(wid: int, manager_id: int | None, start_date: date, skip_id: int | None) -> dict:
    """저장 전 확인: 이 계정 이력을 저장하면 끊기는 앞사람 기간 (저장 안 함). skip_id = 수정 중인 행."""
    if manager_id is None:
        return {"cuts": []}
    with get_dash_engine().connect() as conn:
        cuts = account_cuts(conn, skip_id, {"id": None, "worker_id": wid, "manager_id": manager_id, "start_date": start_date})
        label = _acc_label(manager_id)
        return {"cuts": [{"worker_id": c["worker_id"], "name": _worker_name(conn, c["worker_id"]), "label": label,
                          "start": _iso(c["start"]), "cut_on": _iso(c["cut_on"]),
                          "end_on": _iso(c["cut_on"] - timedelta(days=1))} for c in cuts]}


def insert_account(conn, wid: int, manager_id: int | None, start_date: date, email: str) -> int:
    check_unlocked(conn, start_date, "고정 계정 이력")    
    conn.execute(text("""
        UPDATE worker_accounts SET deleted_at = NOW(), deleted_by = :e
        WHERE worker_id = :w AND start_date = :s AND deleted_at IS NULL
    """), {"w": wid, "s": start_date, "e": email})
    return int(conn.execute(text("""
        INSERT INTO worker_accounts (worker_id, manager_id, start_date, created_by)
        VALUES (:w, :m, :s, :e) RETURNING id
    """), {"w": wid, "m": manager_id, "s": start_date, "e": email}).scalar_one())


def assign_account(wid: int, manager_id: int | None, start_date: date, email: str, cut_prev: bool = False) -> int:
    with get_dash_engine().begin() as conn:
        if not conn.execute(text("SELECT 1 FROM workers WHERE id = :w AND deleted_at IS NULL"),
                            {"w": wid}).fetchone():
            raise ValueError("인력을 찾을 수 없습니다")
        new = {"id": None, "worker_id": wid, "manager_id": manager_id, "start_date": start_date}
        cuts = account_cuts(conn, None, new) if cut_prev else []     # [S3-P2h-3e] 화면에서 확인했을 때만
        check_account(conn, wid, None, new, cuts)
        for c in cuts:
            insert_account(conn, c["worker_id"], None, c["cut_on"], email)
        return insert_account(conn, wid, manager_id, start_date, email)



def update_rate(rid: int, body: dict, email: str) -> int:
    """계약 이력 수정 = 기존 행 삭제 표시 + 새 행 저장 (한 트랜잭션 → 변경 기록 보존). 새 행 id 반환."""
    with get_dash_engine().begin() as conn:
        old = conn.execute(text("""
            SELECT r.worker_id, w.income_type, r.effective_from FROM worker_pay_rates r
            JOIN workers w ON w.id = r.worker_id AND w.deleted_at IS NULL
            WHERE r.id = :r AND r.deleted_at IS NULL
        """), {"r": rid}).fetchone()
        if not old:
            raise ValueError("계약 이력을 찾을 수 없습니다 (이미 수정·삭제됨 — 새로고침하세요)")
        wid = int(old[0])
        check_unlocked(conn, old[2], "계약 조건")        
        r = check_rate(old[1], body)
        dup = conn.execute(text("""
            SELECT 1 FROM worker_pay_rates
            WHERE worker_id = :w AND effective_from = :f AND deleted_at IS NULL AND id <> :r
        """), {"w": wid, "f": r["effective_from"], "r": rid}).fetchone()
        if dup:
            raise ValueError(f"{r['effective_from']}에 시작하는 다른 계약이 이미 있습니다. 그 행을 수정하세요")
        conn.execute(text("UPDATE worker_pay_rates SET deleted_at = NOW(), deleted_by = :e WHERE id = :r"),
                     {"r": rid, "e": email})
        return insert_rate(conn, wid, r, email)


def update_account(aid: int, manager_id: int | None, start_date: date, email: str, cut_prev: bool = False) -> int:
    """고정 계정 이력 수정 (계정·시작일). 방식은 update_rate와 같음."""
    with get_dash_engine().begin() as conn:
        old = conn.execute(text("""
            SELECT a.worker_id, a.start_date FROM worker_accounts a
            JOIN workers w ON w.id = a.worker_id AND w.deleted_at IS NULL
            WHERE a.id = :a AND a.deleted_at IS NULL
        """), {"a": aid}).fetchone()
        if not old:
            raise ValueError("계정 이력을 찾을 수 없습니다 (이미 수정·삭제됨 — 새로고침하세요)")
        wid = int(old[0])
        check_unlocked(conn, old[1], "고정 계정 이력")        
        dup = conn.execute(text("""
            SELECT 1 FROM worker_accounts
            WHERE worker_id = :w AND start_date = :s AND deleted_at IS NULL AND id <> :a
        """), {"w": wid, "s": start_date, "a": aid}).fetchone()
        if dup:
            raise ValueError(f"{start_date}에 시작하는 다른 계정 이력이 이미 있습니다. 그 행을 수정하세요")
        new = {"id": None, "worker_id": wid, "manager_id": manager_id, "start_date": start_date}
        cuts = account_cuts(conn, aid, new) if cut_prev else []      # [S3-P2h-3e]
        check_account(conn, wid, aid, new, cuts)
        conn.execute(text("UPDATE worker_accounts SET deleted_at = NOW(), deleted_by = :e WHERE id = :a"),
                     {"a": aid, "e": email})
        for c in cuts:
            insert_account(conn, c["worker_id"], None, c["cut_on"], email)
        return insert_account(conn, wid, manager_id, start_date, email)


def delete_rate(rid: int, email: str) -> None:
    with get_dash_engine().begin() as conn:
        row = conn.execute(text("SELECT effective_from FROM worker_pay_rates WHERE id = :r AND deleted_at IS NULL"),
                           {"r": rid}).fetchone()
        if not row:
            raise ValueError("대상을 찾을 수 없거나 이미 삭제되었습니다")
        check_unlocked(conn, row[0], "계약 조건")
        conn.execute(text("UPDATE worker_pay_rates SET deleted_at = NOW(), deleted_by = :e WHERE id = :r"),
                     {"r": rid, "e": email})


def delete_account(aid: int, email: str) -> None:
    with get_dash_engine().begin() as conn:
        row = conn.execute(text("SELECT start_date, worker_id FROM worker_accounts WHERE id = :a AND deleted_at IS NULL"),
                           {"a": aid}).fetchone()
        if not row:
            raise ValueError("대상을 찾을 수 없거나 이미 삭제되었습니다")
        check_unlocked(conn, row[0], "고정 계정 이력")
        check_account(conn, int(row[1]), aid, None)     # [S3-P2h-3e] 지우면 앞 이력이 길어져 겹칠 수 있음
        conn.execute(text("UPDATE worker_accounts SET deleted_at = NOW(), deleted_by = :e WHERE id = :a"),
                     {"a": aid, "e": email})


def set_backup_manager(wid: int, on: bool, email: str) -> None:
    """[P8-a-21] 백업 관리자 — 매출·비용 분석 분류에만 쓰임 (물류비·저장본 금액 불변, 이력 없음)."""
    with get_dash_engine().begin() as conn:
        res = conn.execute(text("UPDATE workers SET backup_manager = :b, updated_by = :e, updated_at = NOW() "
                                "WHERE id = :w AND deleted_at IS NULL"), {"b": bool(on), "e": email, "w": wid})
        if res.rowcount == 0:
            raise ValueError("인력을 찾을 수 없습니다")
