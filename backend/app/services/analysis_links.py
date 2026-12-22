"""[P8-b-1c] 매출·비용 분석 묶음 설정 (dash_db.analysis_links) — 조회·추가·해제.

권한: 조회 analysis R · 변경 analysis U (permissions.RULES). 규칙 = analysis_links_calc.
"""
from __future__ import annotations

import logging

from sqlalchemy import text

from app.database import get_dash_engine
from app.services import analysis_links_calc as lc
from app.services import dash_db
from app.services import sales_service as ss

logger = logging.getLogger("analysis")

SQL_ACTIVE = """SELECT id, kind, account_id, target_account_id, address_id, target_address_id, label, memo,
    created_by, created_at FROM analysis_links WHERE deleted_at IS NULL ORDER BY id"""
SQL_ADDR = """SELECT DISTINCT ON (address_id) address_id, address_name, account_id FROM fact_stop_day
    WHERE address_id = ANY(:ids) ORDER BY address_id, work_date DESC"""
SQL_INS = """INSERT INTO analysis_links
    (kind, account_id, target_account_id, address_id, target_address_id, label, memo, created_by)
    VALUES (:kind, :account_id, :target_account_id, :address_id, :target_address_id, :label, :memo, :e)
    RETURNING id"""


def load(notes: list | None = None) -> lc.Links:
    """계산용. 못 읽으면 묶음 없이 (분석 화면은 계속)."""
    try:
        return lc.Links(dash_db.rows(SQL_ACTIVE))
    except Exception:  # noqa: BLE001
        logger.exception("묶음 설정 조회 실패 — 묶음 없이 계산")
        if notes is not None:
            notes.append("묶음 설정을 읽지 못해 묶음 없이 표시")
        return lc.Links([])


def _addr(ids) -> dict:
    ids = sorted({int(i) for i in ids if i is not None})
    return {int(r["address_id"]): r for r in dash_db.rows(SQL_ADDR, {"ids": ids})} if ids else {}


def list_items() -> dict:
    rows = dash_db.rows(SQL_ACTIVE)
    accs = {int(v) for r in rows for v in (r.get("account_id"), r.get("target_account_id")) if v is not None}
    names = ss._account_names(accs) if accs else {}
    ad = _addr(v for r in rows for v in (r.get("address_id"), r.get("target_address_id")))

    def an(i):
        return (ad.get(int(i)) or {}).get("address_name") if i is not None else None
    items = [{**r, "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
              "kind_label": lc.KIND_LABEL.get(r["kind"], r["kind"]),
              "account_name": names.get(r["account_id"]) if r.get("account_id") is not None else None,
              "target_account_name": names.get(r["target_account_id"]) if r.get("target_account_id") is not None else None,
              "address_name": an(r.get("address_id")), "target_address_name": an(r.get("target_address_id"))}
             for r in rows]
    return {"items": items, "kinds": lc.KIND_LABEL}


def add(kind: str, body: dict, email: str) -> int:
    v0 = lc.check(kind, body, [])   # 형식 먼저
    if v0["kind"] == "attach":
        ids = [v0["address_id"], v0["target_address_id"]]
        got = _addr(ids)
        miss = [i for i in ids if i not in got]
        if miss:
            raise ValueError(f"배송 기록이 없는 배송지 번호입니다 ({', '.join(map(str, miss))})")
    else:
        ids = [v0["account_id"], v0["target_account_id"]]
        names = ss._account_names(ids)
        miss = [i for i in ids if i not in names]
        if miss:
            raise ValueError(f"고객사를 찾을 수 없습니다 ({', '.join(map(str, miss))})")
    with get_dash_engine().begin() as c:
        c.execute(text("LOCK TABLE analysis_links IN SHARE ROW EXCLUSIVE MODE"))
        active = [dict(r) for r in c.execute(text(SQL_ACTIVE)).mappings()]
        v = lc.check(kind, body, active)
        return int(c.execute(text(SQL_INS), {**v, "e": email}).scalar_one())


def remove(item_id: int, email: str) -> None:
    with get_dash_engine().begin() as c:
        n = c.execute(text("""UPDATE analysis_links SET deleted_at = NOW(), deleted_by = :e
            WHERE id = :i AND deleted_at IS NULL"""), {"i": int(item_id), "e": email}).rowcount
    if not n:
        raise ValueError("대상을 찾을 수 없거나 이미 해제되었습니다")
# END analysis_links.py
