"""S2-P4c-1 인센티브 (일 단위 · 운영 계정 기준. 계정 → 사람 배정은 P4c-2).

확정 규칙 (2026-10-13, S2-P4c-1c 보완)
- 제품 수 = 중식 가정식(4) + 중식 프레시밀(23) + 중식 라이트밀(29). 이전 날짜: 석식·파일럿(21)은 참고 표시만
  [D1] 2026-12-01~ (INC_V2_FROM): 파일럿 합산, 대상 = 중식 배송 건 + 혼합 배송 고객사 주문
  (혼합 배송은 배송 건 식사와 무관, 석식 상품도 합산). 그 외 석식은 참고(dinner_qty)
- 제품 수 보정
  ① 배송지 제외 = 그 배송지 수량 전부 빼기 (퀵·다른 매니저 처리·미배송 등)
  ② 조정 목록 = 라인업별 또는 제품 총량 ± 수량을 한 줄씩 추가 (사유 필수, 합산, 삭제는 이력 보존)
- 고객사 수 = 관리자 입력 (수거 포함). 배송지 수·주문 고객사 수는 참고. 미입력이면 고객사 인센티브 보류
- 금액 = 구간표(DB, 적용 시작일 이력) → incentive_calc
- 미지급(과실)은 데일리 인센티브만 0원. 특수 수당(단가 × 건수)은 별도 합산
- 마감된 달·미래 날짜는 입력 불가
"""
from __future__ import annotations

import calendar
import pickle
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from sqlalchemy import bindparam, text

from app.database import get_dash_engine, get_engine
from app.services import dash_db, meal_rules
from app.services.cost_calc import effective_on
from app.services.incentive_calc import assign_owner, check_bands, day_row, lineups_for
from app.services.manager_service import _iso, _rds_managers, today
from app.services.worker_service import check_unlocked

GAJUNG_IDS = (4,)
FRESH_IDS = (23,)
LIGHT_IDS = (29,)
MIL_IDS = FRESH_IDS + LIGHT_IDS
DINNER_REF_IDS = meal_rules.DINNER_IDS   # 석식 상품(구 2·30·31 + 신 35·36·37) — 참고 (혼합 배송 고객사는 합산, D1)
PILOT_REF_IDS = (21,)           # 파일럿 가정식 — 2026-12-01부터 합산, 이전은 표시만
ALL_IDS = GAJUNG_IDS + MIL_IDS + DINNER_REF_IDS + PILOT_REF_IDS
EXCLUDE_REASONS = {"quick": "퀵 발송", "other_manager": "다른 매니저 처리",
                   "not_delivered": "미배송·취소", "mixed_skip": "혼합 배송 미포함", "other": "기타"}
TOTAL_LABEL = "제품 총량"

# 배송지별 수량. 수량은 배송지 단위로 먼저 묶은 뒤 붙임 → delivery 행이 여러 개여도 수량이 두 번 잡히지 않음
SQL_STOPS = """
SELECT x.work_date, x.manager_id, x.address_id, a.name AS address_name,
       COALESCE(q.gajung_qty, 0) AS gajung_qty,
       COALESCE(q.fresh_qty, 0) AS fresh_qty,
       COALESCE(q.light_qty, 0) AS light_qty,
       COALESCE(q.fresh_qty, 0) + COALESCE(q.light_qty, 0) AS mil_qty,
       COALESCE(q.dinner_qty, 0) AS dinner_qty,
       COALESCE(q.pilot_qty, 0) AS pilot_qty,
       COALESCE(q.order_accounts, 0) AS order_accounts
FROM (
    SELECT d.date AS work_date, d.manager_id, d.address_id
    FROM delivery d
    WHERE d.date BETWEEN :s AND :e AND d.deleted_at IS NULL AND d.manager_id IS NOT NULL
    GROUP BY d.date, d.manager_id, d.address_id
) x
LEFT JOIN (
    SELECT o.delivery_date, o.address_id,
           SUM(CASE WHEN od.product_id IN :gajung THEN od.quantity ELSE 0 END) AS gajung_qty,
           SUM(CASE WHEN od.product_id IN :fresh THEN od.quantity ELSE 0 END) AS fresh_qty,
           SUM(CASE WHEN od.product_id IN :light THEN od.quantity ELSE 0 END) AS light_qty,
           SUM(CASE WHEN od.product_id IN :dinner THEN od.quantity ELSE 0 END) AS dinner_qty,
           SUM(CASE WHEN od.product_id IN :pilot THEN od.quantity ELSE 0 END) AS pilot_qty,
           COUNT(DISTINCT o.account_id) AS order_accounts
    FROM orders o
    LEFT JOIN `order-details` od ON od.order_id = o.id AND od.is_refund = 0
         AND od.deleted_at IS NULL AND od.product_id IN :all_ids
    WHERE o.delivery_date BETWEEN :s AND :e AND o.deleted_at IS NULL
    GROUP BY o.delivery_date, o.address_id
) q ON q.delivery_date = x.work_date AND q.address_id = x.address_id
LEFT JOIN addresses a ON a.id = x.address_id
ORDER BY x.work_date, x.manager_id, x.address_id
"""

# [D1] 2026-12-01~ : 주문 → 배송 건 직접 연결 (orders.delivery_id = delivery.id, 인덱스 있음)
# 인센티브 대상 = 중식 배송 + 혼합 배송 고객사(accounts.combined_meal_delivery = 1) 주문
# 석식 상품은 혼합 배송 고객사 주문만 같은 라인업에 합산(mix_*로 따로도 셈), 나머지는 참고(dinner_qty)
_T = "(d.meal_type = 'lunch' OR COALESCE(ac.combined_meal_delivery, 0) = 1)"
_C = "(COALESCE(ac.combined_meal_delivery, 0) = 1)"
SQL_STOPS_V2 = f"""
SELECT d.date AS work_date, d.manager_id, d.address_id, MAX(a.name) AS address_name,
       MAX(CASE WHEN {_T} THEN 1 ELSE 0 END) AS inc_target,
       MAX(CASE WHEN {_C} THEN 1 ELSE 0 END) AS mixed,
       MAX(CASE WHEN NOT {_T} THEN 1 ELSE 0 END) AS dinner_ref,
       SUM(CASE WHEN ({_T} AND od.product_id IN :gajung) OR ({_C} AND od.product_id IN :d_gajung)
                THEN od.quantity ELSE 0 END) AS gajung_qty,
       SUM(CASE WHEN ({_T} AND od.product_id IN :fresh) OR ({_C} AND od.product_id IN :d_fresh)
                THEN od.quantity ELSE 0 END) AS fresh_qty,
       SUM(CASE WHEN ({_T} AND od.product_id IN :light) OR ({_C} AND od.product_id IN :d_light)
                THEN od.quantity ELSE 0 END) AS light_qty,
       SUM(CASE WHEN {_T} AND od.product_id IN :pilot THEN od.quantity ELSE 0 END) AS pilot_qty,
       SUM(CASE WHEN {_C} AND od.product_id IN :d_gajung THEN od.quantity ELSE 0 END) AS mix_gajung_qty,
       SUM(CASE WHEN {_C} AND od.product_id IN :d_fresh THEN od.quantity ELSE 0 END) AS mix_fresh_qty,
       SUM(CASE WHEN {_C} AND od.product_id IN :d_light THEN od.quantity ELSE 0 END) AS mix_light_qty,
       SUM(CASE WHEN (NOT {_C} AND od.product_id IN :dinner) OR (NOT {_T} AND od.product_id IN :lunch_all)
                THEN od.quantity ELSE 0 END) AS dinner_qty,
       COUNT(DISTINCT CASE WHEN {_T} THEN o.account_id END) AS order_accounts
FROM delivery d
LEFT JOIN orders o ON o.delivery_id = d.id AND o.deleted_at IS NULL
LEFT JOIN accounts ac ON ac.id = o.account_id
LEFT JOIN `order-details` od ON od.order_id = o.id AND od.is_refund = 0
     AND od.deleted_at IS NULL AND od.product_id IN :all_ids
LEFT JOIN addresses a ON a.id = d.address_id
WHERE d.date BETWEEN :s AND :e AND d.deleted_at IS NULL AND d.manager_id IS NOT NULL
GROUP BY d.date, d.manager_id, d.address_id
ORDER BY d.date, d.manager_id, d.address_id
"""

SQL_ACC = """
SELECT DISTINCT ON (manager_id, adj_date) id, manager_id, adj_date, value, reason, created_by, created_at
FROM incentive_adjustments
WHERE deleted_at IS NULL AND adj_date BETWEEN :s AND :e AND field = 'accounts'
ORDER BY manager_id, adj_date, created_at DESC, id DESC
"""
SQL_QADJ = """SELECT id, manager_id, work_date, product_id, qty, reason, created_by, created_at
FROM incentive_qty_adjustments WHERE deleted_at IS NULL AND work_date BETWEEN :s AND :e ORDER BY id"""
SQL_EXCL = """SELECT id, manager_id, work_date, address_id, reason, memo, created_by, created_at
FROM incentive_exclusions WHERE deleted_at IS NULL AND work_date BETWEEN :s AND :e"""
SQL_EXTRAS = """SELECT id, manager_id, work_date, item_id, item_name, qty, unit_amount, amount, memo, created_by, created_at
FROM incentive_extras WHERE deleted_at IS NULL AND work_date BETWEEN :s AND :e ORDER BY id"""
SQL_HOLDS = """SELECT id, manager_id, hold_date, reason, created_by, created_at
FROM incentive_holds WHERE released_at IS NULL AND hold_date BETWEEN :s AND :e ORDER BY id"""


# ---------- 운영 DB (RDS) ----------
_V1_KEYS = ("gajung", "fresh", "light", "dinner", "pilot", "all_ids")
_V2_KEYS = ("gajung", "fresh", "light", "pilot", "d_gajung", "d_fresh", "d_light", "dinner", "lunch_all", "all_ids")


def _query_stops(sql: str, keys: tuple, s: date, e: date) -> list[dict]:
    lists = {"gajung": GAJUNG_IDS, "fresh": FRESH_IDS, "light": LIGHT_IDS, "pilot": PILOT_REF_IDS,
             "dinner": DINNER_REF_IDS, "all_ids": ALL_IDS, "lunch_all": GAJUNG_IDS + MIL_IDS + PILOT_REF_IDS,
             "d_gajung": meal_rules.dinner_ids("gajung"), "d_fresh": meal_rules.dinner_ids("fresh"),
             "d_light": meal_rules.dinner_ids("light")}
    stmt = text(sql).bindparams(*(bindparam(k, expanding=True) for k in keys))
    p = {"s": s, "e": e, **{k: list(lists[k]) for k in keys}}
    with get_engine().connect() as conn:
        return [dict(r) for r in conn.execute(stmt, p).mappings().all()]


def _fetch_stops(s: date, e: date) -> list[dict]:
    """[D1] 2026-12-01 이전 = 기존 조회 그대로(마감 금액 보존), 이후 = 배송 건 연결 조회."""
    v2 = meal_rules.INC_V2_FROM
    out: list[dict] = []
    if s < v2:
        out += _query_stops(SQL_STOPS, _V1_KEYS, s, min(e, v2 - timedelta(days=1)))
    if e >= v2:
        out += _query_stops(SQL_STOPS_V2, _V2_KEYS, max(s, v2), e)
    return out


def _safe_fetch_stops(s: date, e: date) -> list[dict]:
    """터널 실패 시 1회 재시도 (Week 2 표준 패턴)."""
    try:
        return _fetch_stops(s, e)
    except Exception:  # noqa: BLE001
        import app.database as db
        try:
            db._get_tunnel()
        except Exception:  # noqa: BLE001
            pass
        db._engine = None
        return _fetch_stops(s, e)


STOPS_CACHE = "dash:stops:v2" # D1: 석식 ID 35~37 참고 추가 + 12월 새 조회
STOPS_TTL = 21600 # 6시간 (day_cache TTL_OLD와 같음)
STOPS_TTL_ARCHIVE = 604800  # 7일 — 구간 끝이 35일보다 지난 달 (day_cache TTL_ARCHIVE와 같음)
STOPS_RECENT_DAYS = 3      # 최근 3일·이번 달은 저장 안 함 (당일 수정 반영)


def _month_chunks(s: date, e: date) -> list[tuple[date, date]]:
    out, cur = [], s
    while cur <= e:
        last = cur.replace(day=calendar.monthrange(cur.year, cur.month)[1])
        out.append((cur, min(last, e)))
        cur = last + timedelta(days=1)
    return out


def _stops_month(s: date, e: date) -> list[dict]:
    """한 달 이하 구간. 지난 구간은 Redis에 저장해 다음 조회부터 운영 DB를 거치지 않음."""
    from app.services.day_cache import _redis
    cacheable = e < today() - timedelta(days=STOPS_RECENT_DAYS) and (e.year, e.month) != (today().year, today().month)
    key = f"{STOPS_CACHE}:{s.isoformat()}:{e.isoformat()}"
    if cacheable:
        try:
            raw = _redis().get(key)
            if raw:
                return pickle.loads(raw)
        except Exception:  # noqa: BLE001
            pass
    rows = _safe_fetch_stops(s, e)
    if cacheable:
        try:
            ttl = STOPS_TTL_ARCHIVE if e < today() - timedelta(days=35) else STOPS_TTL
            _redis().setex(key, ttl, pickle.dumps(rows))
        except Exception:  # noqa: BLE001
            pass
    return rows


def fetch_stops_range(s: date, e: date) -> list[dict]:
    """기간을 월별로 나눠 동시에 3개씩 조회 (운영 DB 연결 풀 8개 중 매출 4 + 인센티브 3). 순서는 날짜순 유지."""
    chunks = _month_chunks(s, e)
    if len(chunks) == 1:
        return _stops_month(s, e)
    with ThreadPoolExecutor(max_workers=3) as ex:
        parts = list(ex.map(lambda c: _stops_month(*c), chunks))
    return [r for p in parts for r in p]


def _managers() -> dict[int, dict]:
    try:
        return {m["manager_id"]: m for m in _rds_managers()}
    except Exception:  # noqa: BLE001
        return {}


# ---------- 단가표 ----------
def _rate_sets() -> list[dict]:
    sets = dash_db.rows("""SELECT id, effective_from, memo, created_by, created_at
        FROM incentive_rate_sets WHERE deleted_at IS NULL ORDER BY effective_from""")
    bands = dash_db.rows("""SELECT b.set_id, b.kind, b.start_excl, b.end_incl, b.amount
        FROM incentive_rate_bands b JOIN incentive_rate_sets s ON s.id = b.set_id AND s.deleted_at IS NULL
        ORDER BY b.set_id, b.kind, b.start_excl""")
    by: dict[int, dict] = {}
    for b in bands:
        by.setdefault(b["set_id"], {"product": [], "account": []})[b["kind"]].append(
            {"start": int(b["start_excl"]), "end": None if b["end_incl"] is None else int(b["end_incl"]),
             "amount": int(b["amount"])})
    for s in sets:
        s["bands"] = by.get(s["id"], {"product": [], "account": []})
    return sets


def _set_out(s: dict) -> dict:
    return {"id": s["id"], "effective_from": _iso(s["effective_from"]), "memo": s.get("memo"),
            "created_by": s.get("created_by"), "bands": s["bands"]}


def list_rate_sets() -> dict:
    sets = _rate_sets()
    cur = effective_on(sets, today(), "effective_from")
    return {"items": [{**_set_out(s), "current": cur is not None and s["id"] == cur["id"]} for s in reversed(sets)]}


def save_rate_set(sid: int | None, body: dict, email: str) -> dict:
    """새 단가표 추가(sid=None) 또는 수정(= 기존 삭제 표시 + 새로 저장, 이력 보존)."""
    prod = check_bands("product", body["product"])
    acc = check_bands("account", body["account"])
    f = body["effective_from"]
    with get_dash_engine().begin() as conn:
        check_unlocked(conn, f, "인센티브 단가 이력")
        if sid is not None:
            old = conn.execute(text("SELECT effective_from FROM incentive_rate_sets WHERE id = :i AND deleted_at IS NULL"),
                               {"i": sid}).first()
            if not old:
                raise ValueError("단가표를 찾을 수 없습니다 (이미 수정·삭제됨 — 새로고침하세요)")
            check_unlocked(conn, old[0], "인센티브 단가 이력")
            conn.execute(text("UPDATE incentive_rate_sets SET deleted_at = NOW(), deleted_by = :e WHERE id = :i"),
                         {"i": sid, "e": email})
        if conn.execute(text("SELECT 1 FROM incentive_rate_sets WHERE effective_from = :f AND deleted_at IS NULL"),
                        {"f": f}).first():
            raise ValueError(f"{f}에 시작하는 단가표가 이미 있습니다. 그 단가표를 수정하세요")
        new_id = int(conn.execute(text("""INSERT INTO incentive_rate_sets (effective_from, memo, created_by)
            VALUES (:f, :m, :e) RETURNING id"""), {"f": f, "m": body.get("memo"), "e": email}).scalar_one())
        for kind, rows in (("product", prod), ("account", acc)):
            for b in rows:
                conn.execute(text("""INSERT INTO incentive_rate_bands (set_id, kind, start_excl, end_incl, amount)
                    VALUES (:s, :k, :a, :b, :m)"""), {"s": new_id, "k": kind, "a": b["start"], "b": b["end"], "m": b["amount"]})
    return {"ok": True, "id": new_id}


def delete_rate_set(sid: int, email: str) -> dict:
    with get_dash_engine().begin() as conn:
        old = conn.execute(text("SELECT effective_from FROM incentive_rate_sets WHERE id = :i AND deleted_at IS NULL"),
                           {"i": sid}).first()
        if not old:
            raise ValueError("단가표를 찾을 수 없습니다 (이미 수정·삭제됨 — 새로고침하세요)")
        n = conn.execute(text("SELECT COUNT(*) FROM incentive_rate_sets WHERE deleted_at IS NULL")).scalar_one()
        if n <= 1:
            raise ValueError("단가표가 하나뿐이라 삭제할 수 없습니다. 수정으로 바꾸세요")
        check_unlocked(conn, old[0], "인센티브 단가 이력")
        conn.execute(text("UPDATE incentive_rate_sets SET deleted_at = NOW(), deleted_by = :e WHERE id = :i"),
                     {"i": sid, "e": email})
    return {"ok": True}


# ---------- 조립 ----------
def _lineup_label(pid: int | None) -> str:
    if pid is None:
        return TOTAL_LABEL
    lu = lineups_for(True)
    return lu[pid][1] if pid in lu else f"상품 {pid}"


def _excl_out(x: dict) -> dict:
    return {"id": x["id"], "address_id": int(x["address_id"]), "reason": x["reason"],
            "reason_label": EXCLUDE_REASONS.get(x["reason"], x["reason"]), "memo": x.get("memo"),
            "created_by": x.get("created_by"), "created_at": _iso(x.get("created_at"))}


def _extra_out(x: dict) -> dict:
    return {"id": x["id"], "item_id": x["item_id"], "item_name": x["item_name"], "qty": int(x["qty"]),
            "unit_amount": int(x["unit_amount"]), "amount": int(x["amount"]), "memo": x.get("memo"),
            "created_by": x.get("created_by"), "created_at": _iso(x.get("created_at"))}


def _qadj_out(a: dict) -> dict:
    pid = None if a["product_id"] is None else int(a["product_id"])
    return {"id": a["id"], "product_id": pid, "label": _lineup_label(pid), "qty": int(a["qty"]),
            "reason": a["reason"], "created_by": a.get("created_by"), "created_at": _iso(a.get("created_at"))}


def _acc_out(a: dict | None) -> dict | None:
    if not a:
        return None
    return {"value": int(a["value"]), "reason": a.get("reason"), "created_by": a.get("created_by"),
            "created_at": _iso(a.get("created_at"))}


def _stop_out(st: dict, ex: dict, sh: set) -> dict:
    aid = int(st["address_id"])
    g = lambda key: int(st.get(key) or 0)  # noqa: E731
    return {"address_id": aid, "address_name": st.get("address_name"),
            "gajung_qty": g("gajung_qty"), "fresh_qty": g("fresh_qty"), "light_qty": g("light_qty"),
            "mil_qty": g("fresh_qty") + g("light_qty"), "pilot_qty": g("pilot_qty"), "dinner_qty": g("dinner_qty"),
            "mix_qty": g("mix_gajung_qty") + g("mix_fresh_qty") + g("mix_light_qty"),
            "mixed": bool(g("mixed")), "order_accounts": g("order_accounts"),
            "shared": aid in sh, "exclusion": _excl_out(ex[aid]) if aid in ex else None}


def _build(s: date, e: date, *, detail: bool) -> dict[tuple[date, int], dict]:
    stops = fetch_stops_range(s, e)
    p = {"s": s, "e": e}
    acc_rows, qadj, excl = dash_db.rows(SQL_ACC, p), dash_db.rows(SQL_QADJ, p), dash_db.rows(SQL_EXCL, p)
    extras, holds = dash_db.rows(SQL_EXTRAS, p), dash_db.rows(SQL_HOLDS, p)
    sets = _rate_sets()

    by_stop: dict = {}
    by_ref: dict = {}       # [D1] 인센티브 대상이 아닌 배송(일반 석식) — 참고 표시만
    for r in stops:
        k = (r["work_date"], int(r["manager_id"]))
        (by_stop if int(r.get("inc_target", 1)) else by_ref).setdefault(k, []).append(r)
    by_acc = {(r["adj_date"], int(r["manager_id"])): r for r in acc_rows}
    by_qadj: dict = {}
    for r in qadj:
        by_qadj.setdefault((r["work_date"], int(r["manager_id"])), []).append(r)
    by_excl: dict = {}
    for r in excl:
        by_excl.setdefault((r["work_date"], int(r["manager_id"])), {})[int(r["address_id"])] = r
    by_extra: dict = {}
    for r in extras:
        by_extra.setdefault((r["work_date"], int(r["manager_id"])), []).append(r)
    by_hold: dict = {}
    for r in holds:
        by_hold.setdefault((r["hold_date"], int(r["manager_id"])), []).append(r)

    # 같은 날 같은 배송지를 '제외하지 않은' 계정이 2곳 이상 → 수량 중복 경고
    holders: dict = {}
    for (d, mid), lst in by_stop.items():
        ex = by_excl.get((d, mid), {})
        for st in lst:
            aid = int(st["address_id"])
            if aid not in ex:
                holders.setdefault((d, aid), set()).add(mid)
    shared: dict = {}
    for (d, aid), ms in holders.items():
        if len(ms) > 1:
            shared.setdefault(d, set()).add(aid)

    out: dict = {}
    for k in set(by_stop) | set(by_ref) | set(by_acc) | set(by_qadj) | set(by_excl) | set(by_extra) | set(by_hold):
        d, _mid = k
        rs = effective_on(sets, d, "effective_from")
        acc, ex, qa = by_acc.get(k), by_excl.get(k, {}), by_qadj.get(k, [])
        xs, hs, lst = by_extra.get(k, []), by_hold.get(k, []), by_stop.get(k, [])
        ref = by_ref.get(k, [])
        sh = shared.get(d, set())
        adjs = [{"product_id": None if a["product_id"] is None else int(a["product_id"]), "qty": int(a["qty"])}
                for a in qa]
        row = day_row(lst, ex, adjs, int(acc["value"]) if acc else None, rs["bands"] if rs else None,
                      bool(hs), sum(int(x["amount"]) for x in xs), sh,
                      include_pilot=d >= meal_rules.INC_V2_FROM)
        # [D1] 일반 석식 배송 = 금액 제외, 참고 수량·배송지 수만
        row["dinner_qty"] += sum(int(st.get("dinner_qty") or 0) for st in ref)
        row["dinner_stops"] = len(ref) + sum(1 for st in lst if int(st.get("dinner_ref") or 0))   # [D1-d] 같은 매니저가 중식·석식 함께 맡은 배송지 포함
        row["mixed_stops"] = sum(1 for st in lst if int(st.get("mixed") or 0))
        row["order_accounts"] = sum(int(st.get("order_accounts") or 0) for st in lst)
        row["rate_id"] = rs["id"] if rs else None   # [S2-P4c-3c] 화면 입력 미리보기용 (그날 단가표)
        if detail:
            row["stop_list"] = [_stop_out(st, ex, sh) for st in lst]
            row["dinner_list"] = [_stop_out(st, {}, set()) for st in ref]
            row["exclusions"] = [_excl_out(x) for x in ex.values()]
            row["adj_list"] = [_qadj_out(a) for a in qa]
            row["extra_list"] = [_extra_out(x) for x in xs]
            row["hold_list"] = [{"id": h["id"], "reason": h["reason"], "created_by": h.get("created_by"),
                                 "created_at": _iso(h.get("created_at"))} for h in hs]
            row["accounts_info"] = _acc_out(acc)
        out[k] = row
    return out


def _closed(d: date) -> bool:
    return bool(dash_db.rows("SELECT 1 FROM month_closings WHERE month = :m AND reopened_at IS NULL",
                             {"m": d.replace(day=1)}))


def _named(mid: int, r: dict, mgrs: dict) -> dict:
    m = mgrs.get(mid) or {}
    return {"manager_id": mid, "manager_name": m.get("name") or f"계정 {mid}", "color": m.get("color"), **r}


def day_view(d: date) -> dict:
    rows = _build(d, d, detail=True)
    mgrs = _managers()
    ctx, wk = _owner_ctx(d, d), _workers_on(d)
    items = []
    for (_d, mid), r in rows.items():
        it = _named(mid, r, mgrs)
        it["owner"] = _owner_out(ctx, wk, d, mid)
        items.append(it)
    items.sort(key=lambda x: (x["stops"] == 0, x["manager_name"]))
    rs = effective_on(_rate_sets(), d, "effective_from")
    return {
        "date": d.isoformat(), "closed": _closed(d), "future": d > today(),
        "rate": _set_out(rs) if rs else None,
        "extra_items": [i for i in list_extra_items()["items"] if i["active"]],
        "exclude_reasons": EXCLUDE_REASONS,
        "pilot_in_total": d >= meal_rules.INC_V2_FROM,     # [D1] 파일럿 합산 여부 (12/01~)
        "adj_lineups": [{"product_id": None, "label": TOTAL_LABEL}]
                       + [{"product_id": pid, "label": lbl}
                          for pid, (_, lbl) in lineups_for(d >= meal_rules.INC_V2_FROM).items()],
        "items": items,
        # 담당 지정 후보 = 그날 계약(월급·시급)이 있는 활성 인력
        "workers": [{"worker_id": v["worker_id"], "name": v["name"], "pay_type": v["pay_type"],
                     "fixed_name": (mgrs.get(_fixed_mid(ctx, v["worker_id"], d)) or {}).get("name")}
                    for v in wk.values() if v["pay_type"] in ("monthly", "hourly")
                    and (v["active"] or v["end"] is not None)
                    and (v["start"] is None or v["start"] <= d) and (v["end"] is None or d <= v["end"])],
        "totals": {
            "payable": sum(i["payable"] or 0 for i in items),
            "extras": sum(i["extras"] for i in items),
            "total": sum(i["total"] for i in items),
            "need_accounts": sum(1 for i in items if i["status"] == "need_accounts"),
            "held": sum(1 for i in items if i["status"] == "held"),
        },
    }


def month_board(month: date) -> dict:
    s = month.replace(day=1)
    last = calendar.monthrange(s.year, s.month)[1]
    rows = _build(s, s.replace(day=last), detail=False)
    mgrs, t = _managers(), today()
    people: dict[int, dict] = {}
    for (d, mid), r in rows.items():
        p = people.setdefault(mid, {**_named(mid, {}, mgrs), "days": {}, "sum": {
            "incentive": 0, "extras": 0, "total": 0, "work_days": 0, "held_days": 0, "pending_days": 0, "warn_days": 0}})
        p["days"][str(d.day)] = {k: r[k] for k in ("payable", "extras", "total", "status", "product_total",
                                                   "accounts", "stops", "order_accounts",
                                                   "product_incentive", "held", "rate_id")} | {k: int(r.get(k) or 0) for k in ("dinner_stops", "mixed_stops", "mixed_qty", "mix_qty")} | {
            "warn": bool(r["warns"]), "warns": r["warns"]}   # [S2-P4c-3] 계정별 한 달 입력 창 참고값
        sm = p["sum"]
        sm["incentive"] += r["payable"] or 0
        sm["extras"] += r["extras"]
        sm["total"] += r["total"]
        sm["work_days"] += 1 if r["stops"] else 0
        sm["held_days"] += 1 if r["status"] == "held" else 0
        sm["pending_days"] += 1 if r["status"] == "need_accounts" and d <= t else 0
        sm["warn_days"] += 1 if r["warns"] else 0
    ps = sorted(people.values(), key=lambda x: x["manager_name"])
    # [S2-P4c-3c] 이 달에 쓰인 단가표의 고객사 구간 → 화면에서 고객사 수 입력 즉시 금액 미리보기
    used = {c["rate_id"] for p in ps for c in p["days"].values() if c["rate_id"] is not None}
    rates = {str(x["id"]): x["bands"]["account"] for x in _rate_sets() if x["id"] in used}
    return {"month": s.isoformat(), "last_day": last, "closed": _closed(s), "people": ps, "rates": rates,
            "totals": {k: sum(p["sum"][k] for p in ps) for k in ("incentive", "extras", "total", "pending_days")}}


# ---------- 입력 (관리자) ----------
def _check_open(conn, d: date) -> None:
    if d > today():
        raise ValueError("미래 날짜는 입력할 수 없습니다")
    if conn.execute(text("SELECT 1 FROM month_closings WHERE month = :m AND reopened_at IS NULL"),
                    {"m": d.replace(day=1)}).first():
        raise ValueError(f"{d.year}년 {d.month}월은 마감되었습니다. 근무 기록 > 월 표 > 마감 관리에서 해제 후 수정하세요")


def _clear_adj(conn, mid: int, d: date, field: str, email: str) -> int:
    return conn.execute(text("""UPDATE incentive_adjustments SET deleted_at = NOW(), deleted_by = :e
        WHERE manager_id = :m AND adj_date = :d AND field = :f AND deleted_at IS NULL"""),
        {"m": mid, "d": d, "f": field, "e": email}).rowcount


def _insert_adj(conn, mid: int, d: date, field: str, value: int, reason: str | None, email: str) -> None:
    conn.execute(text("""INSERT INTO incentive_adjustments (manager_id, adj_date, field, value, reason, created_by)
        VALUES (:m, :d, :f, :v, :r, :e)"""), {"m": mid, "d": d, "f": field, "v": value, "r": reason, "e": email})


def save_accounts(d: date, items: list[dict], email: str) -> dict:
    """하루 × 여러 계정 고객사 수. value=None → 입력 지우기 (이력은 삭제 표시로 보존)."""
    ids = [int(i["manager_id"]) for i in items]
    if len(ids) != len(set(ids)):
        raise ValueError("같은 계정이 두 번 들어 있습니다")
    saved = cleared = unchanged = 0
    with get_dash_engine().begin() as conn:
        _check_open(conn, d)
        cur = {int(r[0]): int(r[1]) for r in conn.execute(text("""
            SELECT DISTINCT ON (manager_id) manager_id, value FROM incentive_adjustments
            WHERE deleted_at IS NULL AND adj_date = :d AND field = 'accounts'
            ORDER BY manager_id, created_at DESC, id DESC"""), {"d": d}).fetchall()}
        for it in items:
            mid, v = int(it["manager_id"]), it.get("value")
            old = cur.get(mid)
            if v is None:
                if old is None:
                    unchanged += 1
                else:
                    _clear_adj(conn, mid, d, "accounts", email)
                    cleared += 1
            elif old == int(v):
                unchanged += 1
            else:
                _clear_adj(conn, mid, d, "accounts", email)
                _insert_adj(conn, mid, d, "accounts", int(v), None, email)
                saved += 1
    return {"ok": True, "saved": saved, "cleared": cleared, "unchanged": unchanged}


def save_accounts_manager(mid: int, items: list[dict], email: str) -> dict:
    """[S2-P4c-3] 한 계정 × 여러 날 고객사 수 (한 트랜잭션, 하루라도 오류면 전체 취소).
    value=None → 입력 지우기 (이력은 삭제 표시로 보존)."""
    days = [i["work_date"] for i in items]
    if len(days) != len(set(days)):
        raise ValueError("같은 날짜가 두 번 들어 있습니다")
    saved = cleared = unchanged = 0
    with get_dash_engine().begin() as conn:
        for d in sorted(days):
            try:
                _check_open(conn, d)
            except ValueError as e:
                raise ValueError(f"{d.month}/{d.day}: {e}") from None
        cur = {r[0]: int(r[1]) for r in conn.execute(text("""
            SELECT DISTINCT ON (adj_date) adj_date, value FROM incentive_adjustments
            WHERE deleted_at IS NULL AND manager_id = :m AND field = 'accounts' AND adj_date BETWEEN :s AND :e
            ORDER BY adj_date, created_at DESC, id DESC"""), {"m": mid, "s": min(days), "e": max(days)}).fetchall()}
        for it in sorted(items, key=lambda x: x["work_date"]):
            d, v = it["work_date"], it.get("value")
            old = cur.get(d)
            if v is None:
                if old is None:
                    unchanged += 1
                else:
                    _clear_adj(conn, mid, d, "accounts", email)
                    cleared += 1
            elif old == int(v):
                unchanged += 1
            else:
                _clear_adj(conn, mid, d, "accounts", email)
                _insert_adj(conn, mid, d, "accounts", int(v), None, email)
                saved += 1
    return {"ok": True, "saved": saved, "cleared": cleared, "unchanged": unchanged}


# ---------- 제품 수 조정 목록 (S2-P4c-1c) ----------
def add_qty_adj(body: dict, email: str) -> dict:
    d, mid = body["work_date"], int(body["manager_id"])
    pid = body.get("product_id")
    if pid is not None and int(pid) not in lineups_for(d >= meal_rules.INC_V2_FROM):
        raise ValueError("조정할 수 없는 구분입니다 (가정식·프레시밀·라이트밀·파일럿 가정식(12월부터) 또는 제품 총량)")
    qty = int(body["qty"])
    if qty == 0:
        raise ValueError("조정 수량은 0이 아니어야 합니다 (예: -3, +2)")
    reason = (body.get("reason") or "").strip()
    if not reason:
        raise ValueError("조정 사유를 입력하세요 (예: 퀵으로 3개 발송)")
    with get_dash_engine().begin() as conn:
        _check_open(conn, d)
        aid = conn.execute(text("""INSERT INTO incentive_qty_adjustments
            (manager_id, work_date, product_id, qty, reason, created_by)
            VALUES (:m, :d, :p, :q, :r, :e) RETURNING id"""),
            {"m": mid, "d": d, "p": None if pid is None else int(pid), "q": qty, "r": reason, "e": email}).scalar_one()
    return {"ok": True, "id": int(aid)}


def delete_qty_adj(aid: int, reason: str, email: str) -> dict:
    with get_dash_engine().begin() as conn:
        r = conn.execute(text("SELECT work_date FROM incentive_qty_adjustments WHERE id = :i AND deleted_at IS NULL"),
                         {"i": aid}).first()
        if not r:
            raise ValueError("조정 기록을 찾을 수 없습니다 (이미 삭제됨 — 새로고침하세요)")
        _check_open(conn, r[0])
        conn.execute(text("""UPDATE incentive_qty_adjustments SET deleted_at = NOW(), deleted_by = :e,
            delete_reason = :r WHERE id = :i"""), {"i": aid, "e": email, "r": reason})
    return {"ok": True}


# ---------- 배송지 제외 ----------
def add_exclusion(body: dict, email: str) -> dict:
    d, mid, aid = body["work_date"], int(body["manager_id"]), int(body["address_id"])
    if not any(int(r["manager_id"]) == mid and int(r["address_id"]) == aid and int(r.get("inc_target", 1))
               for r in _safe_fetch_stops(d, d)):
        raise ValueError("그날 이 계정의 인센티브 대상 배송지가 아닙니다 (일반 석식 배송은 제외할 필요 없음 — 새로고침 후 다시 선택하세요)")
    with get_dash_engine().begin() as conn:
        _check_open(conn, d)
        if conn.execute(text("""SELECT 1 FROM incentive_exclusions WHERE manager_id = :m AND work_date = :d
                AND address_id = :a AND deleted_at IS NULL"""), {"m": mid, "d": d, "a": aid}).first():
            raise ValueError("이미 제외된 배송지입니다")
        xid = conn.execute(text("""INSERT INTO incentive_exclusions (manager_id, work_date, address_id, reason, memo, created_by)
            VALUES (:m, :d, :a, :r, :memo, :e) RETURNING id"""),
            {"m": mid, "d": d, "a": aid, "r": body["reason"], "memo": body.get("memo"), "e": email}).scalar_one()
    return {"ok": True, "id": int(xid)}


def delete_exclusion(xid: int, email: str) -> dict:
    with get_dash_engine().begin() as conn:
        r = conn.execute(text("SELECT work_date FROM incentive_exclusions WHERE id = :i AND deleted_at IS NULL"),
                         {"i": xid}).first()
        if not r:
            raise ValueError("제외 기록을 찾을 수 없습니다 (이미 해제됨 — 새로고침하세요)")
        _check_open(conn, r[0])
        conn.execute(text("UPDATE incentive_exclusions SET deleted_at = NOW(), deleted_by = :e WHERE id = :i"),
                     {"i": xid, "e": email})
    return {"ok": True}


# ---------- 특수 수당 (단가 × 건수, 인센티브 미지급과 무관) ----------
def list_extra_items() -> dict:
    rows = dash_db.rows("""SELECT id, name, unit_amount, active, sort_order, memo
        FROM incentive_extra_items ORDER BY active DESC, sort_order, name""")
    return {"items": [{"id": r["id"], "name": r["name"],
                       "unit_amount": None if r["unit_amount"] is None else int(r["unit_amount"]),
                       "active": bool(r["active"]), "sort_order": int(r["sort_order"]), "memo": r.get("memo")}
                      for r in rows]}


def save_extra_item(iid: int | None, body: dict, email: str) -> dict:
    """unit_amount 있음 = 고정 금액(기본 단가), None = 수시 입력. 바꿔도 이미 입력한 수당 금액은 그대로."""
    name = (body.get("name") or "").strip()
    if not name:
        raise ValueError("품목 이름을 입력하세요")
    p = {"n": name, "u": body.get("unit_amount"), "a": bool(body.get("active", True)),
         "s": int(body.get("sort_order") or 0), "m": body.get("memo"), "e": email, "i": iid or 0}
    with get_dash_engine().begin() as conn:
        if conn.execute(text("SELECT 1 FROM incentive_extra_items WHERE name = :n AND id <> :i"), p).first():
            raise ValueError(f"'{name}' 품목이 이미 있습니다 (사용 안 함 상태일 수 있습니다 — 목록에서 다시 켜세요)")
        if iid is None:
            new_id = conn.execute(text("""INSERT INTO incentive_extra_items (name, unit_amount, active, sort_order, memo, created_by)
                VALUES (:n, :u, :a, :s, :m, :e) RETURNING id"""), p).scalar_one()
            return {"ok": True, "id": int(new_id)}
        res = conn.execute(text("""UPDATE incentive_extra_items SET name = :n, unit_amount = :u, active = :a,
            sort_order = :s, memo = :m, updated_by = :e, updated_at = NOW() WHERE id = :i"""), p)
        if res.rowcount == 0:
            raise ValueError("품목을 찾을 수 없습니다")
    return {"ok": True, "id": iid}


def _extra_warns(conn, mid: int, d: date, item: dict, unit: int) -> list[str]:
    w: list[str] = []
    base = item.get("unit_amount")
    if base and int(base) != unit:
        w.append(f"기본 단가 {int(base):,}원과 다른 단가({unit:,}원)로 저장했습니다")
    n = conn.execute(text("""SELECT COUNT(*) FROM incentive_extras WHERE manager_id = :m AND work_date = :d
        AND item_id = :i AND deleted_at IS NULL"""), {"m": mid, "d": d, "i": item["id"]}).scalar_one()
    if n:
        w.append(f"같은 날 '{item['name']}'이(가) {n}줄 더 있습니다 — 중복 입력이 아닌지 확인하세요")
    return w


def _insert_extra(conn, mid: int, d: date, item: dict, qty: int, unit: int, memo: str | None, email: str) -> int:
    return int(conn.execute(text("""INSERT INTO incentive_extras
        (manager_id, work_date, item_id, item_name, qty, unit_amount, amount, memo, created_by)
        VALUES (:m, :d, :i, :n, :q, :u, :a, :memo, :e) RETURNING id"""),
        {"m": mid, "d": d, "i": item["id"], "n": item["name"], "q": qty, "u": unit, "a": qty * unit,
         "memo": memo, "e": email}).scalar_one())


def add_extra(body: dict, email: str) -> dict:
    d, mid = body["work_date"], int(body["manager_id"])
    with get_dash_engine().begin() as conn:
        _check_open(conn, d)
        row = conn.execute(text("SELECT id, name, unit_amount, active FROM incentive_extra_items WHERE id = :i"),
                           {"i": body["item_id"]}).mappings().first()
        if not row or not row["active"]:
            raise ValueError("사용할 수 없는 품목입니다 (특수 수당 품목 목록 확인)")
        item = dict(row)
        unit = body.get("unit_amount") or item["unit_amount"]
        if not unit:
            raise ValueError(f"'{item['name']}'은(는) 수시 입력 품목이라 단가를 입력해야 합니다")
        unit, qty = int(unit), int(body["qty"])
        warns = _extra_warns(conn, mid, d, item, unit)
        xid = _insert_extra(conn, mid, d, item, qty, unit, body.get("memo"), email)
    return {"ok": True, "id": xid, "warns": warns}


def update_extra(xid: int, body: dict, email: str) -> dict:
    """수정 = 기존 행 삭제 표시 + 새 행 (이력 보존)"""
    with get_dash_engine().begin() as conn:
        old = conn.execute(text("""SELECT x.manager_id, x.work_date, x.item_id, x.item_name,
                x.unit_amount AS row_unit, i.unit_amount AS base_unit
            FROM incentive_extras x JOIN incentive_extra_items i ON i.id = x.item_id
            WHERE x.id = :i AND x.deleted_at IS NULL"""), {"i": xid}).mappings().first()
        if not old:
            raise ValueError("특수 수당 기록을 찾을 수 없습니다 (이미 수정·삭제됨 — 새로고침하세요)")
        _check_open(conn, old["work_date"])
        conn.execute(text("""UPDATE incentive_extras SET deleted_at = NOW(), deleted_by = :e, delete_reason = '수정'
            WHERE id = :i"""), {"i": xid, "e": email})
        item = {"id": old["item_id"], "name": old["item_name"], "unit_amount": old["base_unit"]}
        unit = int(body.get("unit_amount") or old["row_unit"] or 0)
        if unit <= 0:
            raise ValueError("단가를 입력하세요")
        mid = int(old["manager_id"])
        warns = _extra_warns(conn, mid, old["work_date"], item, unit)
        new_id = _insert_extra(conn, mid, old["work_date"], item, int(body["qty"]), unit, body.get("memo"), email)
    return {"ok": True, "id": new_id, "warns": warns}


def delete_extra(xid: int, reason: str, email: str) -> dict:
    with get_dash_engine().begin() as conn:
        r = conn.execute(text("SELECT work_date FROM incentive_extras WHERE id = :i AND deleted_at IS NULL"),
                         {"i": xid}).first()
        if not r:
            raise ValueError("특수 수당 기록을 찾을 수 없습니다 (이미 수정·삭제됨 — 새로고침하세요)")
        _check_open(conn, r[0])
        conn.execute(text("""UPDATE incentive_extras SET deleted_at = NOW(), deleted_by = :e, delete_reason = :r
            WHERE id = :i"""), {"i": xid, "e": email, "r": reason})
    return {"ok": True}


# ---------- 미지급 (데일리 인센티브만 0원, 하루 여러 건) ----------
def add_hold(d: date, mid: int, reason: str, email: str) -> dict:
    with get_dash_engine().begin() as conn:
        _check_open(conn, d)
        hid = conn.execute(text("""INSERT INTO incentive_holds (manager_id, hold_date, reason, created_by)
            VALUES (:m, :d, :r, :e) RETURNING id"""), {"m": mid, "d": d, "r": reason, "e": email}).scalar_one()
    return {"ok": True, "id": int(hid)}


def release_hold(hid: int, reason: str, email: str) -> dict:
    with get_dash_engine().begin() as conn:
        r = conn.execute(text("SELECT hold_date FROM incentive_holds WHERE id = :i AND released_at IS NULL"),
                         {"i": hid}).first()
        if not r:
            raise ValueError("미지급 기록을 찾을 수 없습니다 (이미 해제됨 — 새로고침하세요)")
        _check_open(conn, r[0])
        conn.execute(text("""UPDATE incentive_holds SET released_at = NOW(), released_by = :e, release_reason = :r
            WHERE id = :i"""), {"i": hid, "e": email, "r": reason})
    return {"ok": True}


# ---------- S2-P4c-2 계정 → 담당자 (정규직 포함 · 근무표 '인센티브' 칸은 시급제만) ----------
SQL_OWNERS = """SELECT id, work_date, manager_id, worker_id, memo, mode, created_by, created_at FROM incentive_owners
WHERE deleted_at IS NULL AND work_date BETWEEN :s AND :e"""


def _owner_ctx(s: date, e: date) -> dict:
    """배정에 필요한 기록을 한 번에 읽음 (기간 s~e)."""
    p = {"s": s, "e": e}
    ctx: dict = {"day_acc": {}, "logged": {}, "off": {}, "accs": {}, "chosen": {}, "taken": {}}
    for lg in dash_db.rows("""SELECT worker_id, work_date, manager_id, ride_along FROM work_logs
                              WHERE deleted_at IS NULL AND work_date BETWEEN :s AND :e""", p):
        if lg["ride_along"]:      # [S2-P4e] 동승 = 담당·차량 판정에서 제외 (인건비는 물류비에서 그날 계정으로)
            continue
        wid, d = int(lg["worker_id"]), lg["work_date"]
        mid = None if lg["manager_id"] is None else int(lg["manager_id"])
        ctx["day_acc"].setdefault(d, {})[wid] = mid
        if mid is not None:
            ctx["logged"].setdefault((d, mid), []).append(wid)
    for o in dash_db.rows("""SELECT worker_id, work_date FROM work_offs
                             WHERE deleted_at IS NULL AND work_date BETWEEN :s AND :e""", p):
        ctx["off"].setdefault(o["work_date"], set()).add(int(o["worker_id"]))
    for a in dash_db.rows("SELECT worker_id, manager_id, start_date FROM worker_accounts WHERE deleted_at IS NULL"):
        ctx["accs"].setdefault(int(a["worker_id"]), []).append(a)
        
    # [S3-P2h-3d-4] 퇴사일 — 고정 계정은 퇴사일까지만 (저장 검사 hold_spans와 같은 규칙)
    ctx["ends"] = {int(r["id"]): r["end_date"] for r in dash_db.rows(
        "SELECT id, end_date FROM workers WHERE deleted_at IS NULL AND end_date IS NOT NULL")}
        
    for c in dash_db.rows(SQL_OWNERS, p):
        d, mid, wid = c["work_date"], int(c["manager_id"]), int(c["worker_id"])
        ctx["chosen"][(d, mid)] = c
        if (c.get("mode") or "replace") == "replace":   # [S2-P4c-2] 추가 담당은 본인 고정 계정 담당 유지
            ctx["taken"].setdefault(d, {}).setdefault(wid, set()).add(mid)
    return ctx


def _fixed_mid(ctx: dict, wid: int, d: date) -> int | None:
    end = ctx.get("ends", {}).get(wid)
    if end is not None and d > end:      # [S3-P2h-3d-4] 퇴사일 다음 날부터는 고정 계정 없음
        return None
    a = effective_on(ctx["accs"].get(wid, []), d, "start_date")
    return int(a["manager_id"]) if a and a["manager_id"] is not None else None


def _owner(ctx: dict, d: date, mid: int) -> tuple[int | None, str | None, str | None]:
    c = ctx["chosen"].get((d, mid))
    fixed = [w for w in ctx["accs"] if _fixed_mid(ctx, w, d) == mid]
    taken = {w for w, ms in ctx["taken"].get(d, {}).items() if mid not in ms}
    return assign_owner(mid, ctx["logged"].get((d, mid), []), fixed, ctx["day_acc"].get(d, {}),
                        ctx["off"].get(d, set()), int(c["worker_id"]) if c else None, taken)


def _owner_out(ctx: dict, wk: dict, d: date, mid: int) -> dict:
    wid, src, why = _owner(ctx, d, mid)
    c = ctx["chosen"].get((d, mid))
    return {"worker_id": wid, "name": (wk.get(wid) or {}).get("name") if wid is not None else None,
            "source": src, "why": why, "memo": c.get("memo") if c else None,
            "mode": (c.get("mode") or "replace") if c else None}


def _workers_on(d: date) -> dict[int, dict]:
    """인력별 그날 계약 형태 (monthly / hourly / none / None=계약 없음)."""
    rates: dict[int, list[dict]] = {}
    for r in dash_db.rows("SELECT worker_id, pay_type, effective_from FROM worker_pay_rates WHERE deleted_at IS NULL"):
        rates.setdefault(int(r["worker_id"]), []).append(r)
    out: dict[int, dict] = {}
    for w in dash_db.rows("SELECT id, name, income_type, active, start_date, end_date FROM workers WHERE deleted_at IS NULL ORDER BY name"):
        r = effective_on(rates.get(int(w["id"]), []), d, "effective_from")
        out[int(w["id"])] = {"worker_id": int(w["id"]), "name": w["name"], "income_type": w["income_type"],
                             "active": bool(w["active"]), "pay_type": r["pay_type"] if r else None,
                             "start": w["start_date"], "end": w["end_date"]}
    return out


def save_owner(d: date, mid: int, wid: int | None, memo: str | None, email: str,
               mode: str = "replace") -> dict:
    """계정 그날 담당 지정 / 해제(wid=None → 기본 규칙). 수정 = 기존 행 삭제 표시 + 새 행.
    미래 날짜 허용 (예정된 대체 근무), 마감된 달은 불가.
    [S2-P4c-2] mode = add(본인 고정 계정 유지 + 이 계정 추가) / replace(본인 계정 대신 이 계정).
    퇴사자는 재직 기간(입사일~퇴사일) 안의 날짜면 지정 가능."""
    with get_dash_engine().begin() as conn:
        if conn.execute(text("SELECT 1 FROM month_closings WHERE month = :m AND reopened_at IS NULL"),
                        {"m": d.replace(day=1)}).first():
            raise ValueError(f"{d.year}년 {d.month}월은 마감되었습니다. 근무 기록 > 월 표 > 마감 관리에서 해제 후 수정하세요")
        if wid is not None:
            w = conn.execute(text("""SELECT name, active, start_date, end_date FROM workers
                WHERE id = :w AND deleted_at IS NULL"""), {"w": wid}).first()
            if not w:
                raise ValueError("인력을 찾을 수 없습니다 (새로고침하세요)")
            name, active, start, end = w[0], w[1], w[2], w[3]
            if end is not None and d > end:
                raise ValueError(f"{name}은(는) {end} 퇴사 — 그 뒤 날짜에는 지정할 수 없습니다")
            if start is not None and d < start:
                raise ValueError(f"{name}은(는) {start} 입사 — 그 전 날짜에는 지정할 수 없습니다")
            if not active and end is None:
                raise ValueError(f"{name}은(는) 비활성 인력입니다 (퇴사일이 없음)")
        old = conn.execute(text("""SELECT id, worker_id, memo, mode FROM incentive_owners
            WHERE work_date = :d AND manager_id = :m AND deleted_at IS NULL"""), {"d": d, "m": mid}).first()
        if (old is None and wid is None) or (old is not None and wid is not None
                                              and (int(old[1]), old[2], old[3]) == (wid, memo, mode)):
            return {"ok": True, "changed": False}
        if old:
            conn.execute(text("UPDATE incentive_owners SET deleted_at = NOW(), deleted_by = :e WHERE id = :i"),
                         {"i": old[0], "e": email})
        if wid is not None:
            conn.execute(text("""INSERT INTO incentive_owners (work_date, manager_id, worker_id, memo, mode, created_by)
                VALUES (:d, :m, :w, :memo, :mode, :e)"""),
                         {"d": d, "m": mid, "w": wid, "memo": memo, "mode": mode, "e": email})
    return {"ok": True, "changed": True}


def person_month(month: date) -> dict:
    """그 달 계정×일자 금액을 담당자에게 배정 (담당 지정 → 근무 기록 그날 계정 → 고정 계정)."""
    s = month.replace(day=1)
    e = s.replace(day=calendar.monthrange(s.year, s.month)[1])
    rows = _build(s, e, detail=False)
    ctx = _owner_ctx(s, e)
    mgrs, t = _managers(), today()
    people: dict[int, dict] = {}
    unassigned: list[dict] = []
    for (d, mid), r in sorted(rows.items()):
        pay, ext = int(r["payable"] or 0), int(r["extras"])
        pending = r["status"] == "need_accounts" and int(r.get("stops") or 0) > 0 and d <= t
        if not (pay or ext or pending):
            continue
        wid, src, why = _owner(ctx, d, mid)
        if wid is None:
            unassigned.append({"date": d.isoformat(), "manager_id": mid,
                               "manager_name": (mgrs.get(mid) or {}).get("name") or f"계정 {mid}",
                               "amount": pay + ext, "pending": pending, "why": why})
            continue
        pp = people.setdefault(wid, {"incentive": 0, "extras": 0, "pending_days": 0, "days": 0, "chosen_days": 0})
        pp["incentive"] += pay
        pp["extras"] += ext
        pp["pending_days"] += 1 if pending else 0
        pp["days"] += 1
        pp["chosen_days"] += 1 if src == "chosen" else 0
    return {"month": s.isoformat(), "people": people, "unassigned": unassigned}


def person_board(month: date) -> dict:
    """S2-P4c-2a 담당자별 인센티브 (정규직 포함 · 같은 배정 규칙).
    on_sheet = 그 달 말일 기준 시급 계약 → 근무표 '인센티브' 칸. 정규직(월급) = 근무표 외 별도 지급"""
    pm = person_month(month)
    s = date.fromisoformat(pm["month"])
    wk = _workers_on(s.replace(day=calendar.monthrange(s.year, s.month)[1]))
    people = []
    for wid, v in pm["people"].items():
        w = wk.get(wid) or {}
        pt = w.get("pay_type")
        people.append({
            "worker_id": wid, "name": w.get("name") or f"인력 {wid}", "income_type": w.get("income_type"),
            "active": bool(w.get("active")), "pay_type": pt, "on_sheet": pt == "hourly",
            "incentive": v["incentive"], "extras": v["extras"], "total": v["incentive"] + v["extras"],
            "days": v["days"], "chosen_days": v["chosen_days"], "pending_days": v["pending_days"],
        })
    people.sort(key=lambda x: (not x["on_sheet"], x["name"]))
    un = pm["unassigned"]
    return {"month": pm["month"], "people": people, "unassigned": un, "totals": {
        "incentive": sum(p["incentive"] for p in people), "extras": sum(p["extras"] for p in people),
        "total": sum(p["total"] for p in people),
        "on_sheet": sum(p["total"] for p in people if p["on_sheet"]),
        "off_sheet": sum(p["total"] for p in people if not p["on_sheet"]),
        "unassigned": sum(u["amount"] for u in un),
    }}
