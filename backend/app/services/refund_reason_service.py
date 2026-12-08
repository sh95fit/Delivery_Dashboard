"""[P7-1a] 환불 사유 관리 — 카테고리·키워드 편집, 메모 묶음·건별 지정, 변경 미리보기.

- 권한: 매출 관리(sales). 조회·미리보기 = R, 편집 = U (permissions.RULES)
- 분류는 저장하지 않는다 → 여기서 바꾼 규칙은 다음 조회부터 지난 데이터에도 바로 반영
- 카테고리는 지우지 않고 끈다(active=false). 지우면 지정 내역이 CASCADE로 함께 사라짐
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import bindparam, text
from sqlalchemy.exc import IntegrityError

from app.database import get_dash_engine, get_engine
from app.services import dash_db
from app.services import revenue_facts_calc as calc
from app.services import revenue_facts_service as rfs
from app.services.day_aggregate import KST

logger = logging.getLogger("refund_reason")

KINDS = ("contains", "exact", "exclude")
RESERVED = {calc.UNCLASSIFIED[1], calc.MULTI[1]}
RESERVED_MAJOR = {calc.UNCLASSIFIED[0], calc.MULTI[0]}       # [P7-1d] 미분류 · 복수


# ---------------------------------------------------------------- 입력 정리 (DB 없음 → 테스트 대상)
def _sort(sort) -> int:
    try:
        sort = int(sort)
    except (TypeError, ValueError):
        raise ValueError("순서는 숫자로 입력하세요") from None
    if not 0 <= sort <= 9999:
        raise ValueError("순서는 0~9999 사이로 입력하세요")
    return sort


def norm_major(name, sort) -> dict:
    """[P7-1d] 대분류 = 관리 목록 (자유 입력 대신 선택 → 오탈자 방지)."""
    name = (name or "").strip()
    if not 1 <= len(name) <= 10:
        raise ValueError("대분류 이름은 1~10자로 입력하세요")
    if name in RESERVED_MAJOR:
        raise ValueError(f"'{name}'은(는) 시스템이 쓰는 이름입니다")
    return {"name": name, "sort": _sort(sort)}


def norm_category(major_id, name, sort) -> dict:
    """[P7-1d] 대분류는 목록에서 고른 id."""
    try:
        mid = int(major_id)
    except (TypeError, ValueError):
        raise ValueError("대분류를 선택하세요") from None
    if mid <= 0:
        raise ValueError("대분류를 선택하세요")
    name = (name or "").strip()
    if not 1 <= len(name) <= 20:
        raise ValueError("카테고리 이름은 1~20자로 입력하세요")
    if name in RESERVED:
        raise ValueError(f"'{name}'은(는) 시스템이 쓰는 이름입니다")
    return {"major_id": mid, "name": name, "sort": _sort(sort)}


def norm_keyword(keyword, kind) -> tuple[str, str]:
    kw = (keyword or "").strip()
    kind = kind or "contains"
    if kind not in KINDS:
        raise ValueError("키워드 종류는 포함·일치·제외 중 하나입니다")
    if len(kw) > 30:
        raise ValueError("키워드는 30자 이내로 입력하세요")
    if not calc.norm(kw):
        raise ValueError("키워드에 한글·영문·숫자가 1자 이상 있어야 합니다")
    return kw, kind


def check_range(frm: date, to: date) -> None:
    if to < frm:
        raise ValueError("조회 종료일이 시작일보다 빠릅니다")
    if (to - frm).days + 1 > rfs.MAX_DAYS:
        raise ValueError(f"조회 기간은 {rfs.MAX_DAYS}일 이내로 지정하세요")


# ---------------------------------------------------------------- DB 헬퍼
DUP = "같은 이름(또는 같은 키워드)이 이미 있습니다"


def _exec(sql: str, params: dict) -> int:
    try:
        with get_dash_engine().begin() as conn:
            return conn.execute(text(sql), params).rowcount
    except IntegrityError as exc:
        raise ValueError(DUP) from exc


def _insert(sql: str, params: dict) -> int:
    try:
        return dash_db.insert_id(sql, params)
    except IntegrityError as exc:
        raise ValueError(DUP) from exc


def _category(cid: int, active_only: bool = False) -> dict:
    rows = dash_db.rows("SELECT id, name, active FROM refund_categories WHERE id = :i", {"i": int(cid)})
    if not rows:
        raise ValueError("카테고리를 찾을 수 없습니다")
    if active_only and not rows[0]["active"]:
        raise ValueError(f"'{rows[0]['name']}'은(는) 꺼진 카테고리입니다 — 먼저 켜세요")
    return rows[0]


# ---------------------------------------------------------------- 카테고리 · 키워드
def taxonomy() -> dict:
    cats = dash_db.rows("""SELECT id, major, major_id, name, sort, active, updated_by, updated_at
        FROM refund_categories ORDER BY sort, id""")
    kws = dash_db.rows("""SELECT id, category_id, keyword, kind, updated_by, updated_at
        FROM refund_keywords ORDER BY kind, id""")
    by = {c["id"]: {**c, "keywords": []} for c in cats}
    for k in kws:
        if k["category_id"] in by:
            by[k["category_id"]]["keywords"].append(k)
    return {"categories": list(by.values()), "kinds": list(KINDS), "majors": majors()}


def _major_name(conn, mid: int) -> str:
    r = conn.execute(text("SELECT name FROM refund_majors WHERE id = :i"), {"i": int(mid)}).first()
    if r is None:
        raise ValueError("대분류를 찾을 수 없습니다")
    return r[0]


def create_category(major_id, name, sort, email: str) -> int:
    v = norm_category(major_id, name, sort)
    try:
        with get_dash_engine().begin() as conn:
            major = _major_name(conn, v["major_id"])
            return int(conn.execute(text("""INSERT INTO refund_categories (major, major_id, name, sort, updated_by)
                VALUES (:major, :major_id, :name, :sort, :e) RETURNING id"""),
                {**v, "major": major, "e": email}).scalar_one())
    except IntegrityError as exc:
        raise ValueError(DUP) from exc


def update_category(cid: int, major_id, name, sort, active: bool, email: str) -> None:
    v = norm_category(major_id, name, sort)
    try:
        with get_dash_engine().begin() as conn:
            major = _major_name(conn, v["major_id"])
            n = conn.execute(text("""UPDATE refund_categories SET major = :major, major_id = :major_id, name = :name,
                    sort = :sort, active = :active, updated_by = :e, updated_at = NOW() WHERE id = :i"""),
                {**v, "major": major, "active": bool(active), "e": email, "i": int(cid)}).rowcount
            if n == 0:
                raise ValueError("카테고리를 찾을 수 없습니다")
    except IntegrityError as exc:
        raise ValueError(DUP) from exc


# ---------------------------------------------------------------- [P7-1d] 대분류
def majors() -> list[dict]:
    return dash_db.rows("""SELECT m.id, m.name, m.sort, m.updated_by, m.updated_at,
            COUNT(c.id) AS n_categories,
            COALESCE(array_agg(c.name ORDER BY c.sort, c.id) FILTER (WHERE c.id IS NOT NULL), ARRAY[]::text[]) AS categories
        FROM refund_majors m LEFT JOIN refund_categories c ON c.major_id = m.id
        GROUP BY m.id ORDER BY m.sort, m.id""")


def create_major(name, sort, email: str) -> int:
    v = norm_major(name, sort)
    return _insert("""INSERT INTO refund_majors (name, sort, updated_by) VALUES (:name, :sort, :e) RETURNING id""",
                   {**v, "e": email})


def update_major(mid: int, name, sort, email: str) -> None:
    """이름을 바꾸면 소속 카테고리의 major(이름)도 같은 트랜잭션에서 맞춘다."""
    v = norm_major(name, sort)
    try:
        with get_dash_engine().begin() as conn:
            n = conn.execute(text("""UPDATE refund_majors SET name = :name, sort = :sort, updated_by = :e,
                    updated_at = NOW() WHERE id = :i"""), {**v, "e": email, "i": int(mid)}).rowcount
            if n == 0:
                raise ValueError("대분류를 찾을 수 없습니다")
            conn.execute(text("UPDATE refund_categories SET major = :name WHERE major_id = :i"),
                         {"name": v["name"], "i": int(mid)})
    except IntegrityError as exc:
        raise ValueError(DUP) from exc


def delete_major(mid: int, email: str) -> None:
    """쓰는 카테고리(꺼진 것 포함)가 있으면 거부 — DB FK로도 막힘."""
    with get_dash_engine().begin() as conn:
        used = list(conn.execute(text("SELECT name FROM refund_categories WHERE major_id = :i ORDER BY sort, id"),
                                 {"i": int(mid)}).scalars())
        if used:
            raise ValueError(f"이 대분류를 쓰는 카테고리가 {len(used)}개 있습니다 ({', '.join(used[:5])}) — "
                             "카테고리의 대분류를 먼저 바꾸세요")
        if conn.execute(text("DELETE FROM refund_majors WHERE id = :i"), {"i": int(mid)}).rowcount == 0:
            raise ValueError("대분류를 찾을 수 없습니다")
    logger.info("환불 대분류 삭제 id=%s by %s", mid, email)


def add_keyword(category_id: int, keyword, kind, email: str) -> int:
    kw, kind = norm_keyword(keyword, kind)
    _category(category_id)
    same = dash_db.rows("SELECT keyword FROM refund_keywords WHERE category_id = :c AND kind = :k",
                        {"c": int(category_id), "k": kind})
    if any(calc.norm(r["keyword"]) == calc.norm(kw) for r in same):
        raise ValueError(f"이미 등록된 키워드입니다: {kw}")
    return _insert("""INSERT INTO refund_keywords (category_id, keyword, kind, updated_by)
        VALUES (:c, :kw, :k, :e) RETURNING id""", {"c": int(category_id), "kw": kw, "k": kind, "e": email})


def delete_keyword(kid: int, email: str) -> None:
    if _exec("DELETE FROM refund_keywords WHERE id = :i", {"i": int(kid)}) == 0:
        raise ValueError("키워드를 찾을 수 없습니다")
    logger.info("환불 키워드 삭제 id=%s by %s", kid, email)


# ---------------------------------------------------------------- 메모 묶음 · 건별 조회
def groups(frm: date, to: date) -> dict:
    """메모 묶음 (미분류 → 복수사유 → 나머지). 저장 안 된 날짜는 먼저 채움(오늘·어제 제외)."""
    check_range(frm, to)
    try:
        fill = rfs.ensure_range(frm, to)
        live, failed = fill["live"], fill["failed"]
    except Exception as exc:  # noqa: BLE001 - 채우기 실패해도 저장된 데이터로 보여줌
        logger.exception("환불 스냅샷 채우기 실패 %s~%s", frm, to)
        live, failed = [], [{"date": None, "error": str(exc)}]
    raw, fresh = rfs.recent_refund_rows(frm, to)        # [P7-1f] 최근 10일은 원본
    rows = rfs.classify_rows(raw)
    return {
        "items": calc.memo_groups(rows),
        "total": {"n": len(rows), "amount_vat": sum(int(r["amount_vat"] or 0) for r in rows)},
        "left": sum(1 for r in rows if r["kind"] in ("none", "multi")),
        "live": live, "failed": failed,
        "cells": calc.daily_cells(rows),  # [P7-1e] 집계 카드·차트
        "fresh": fresh,                   # [P7-1f] 원본에서 바로 읽은 날짜
    }


SQL_ADDR_NAMES = "SELECT id, name, account_id FROM addresses WHERE id IN :ids"
SQL_ACC_NAMES = "SELECT id, name FROM accounts WHERE id IN :ids"


def _names(addr_ids: set, acc_ids: set) -> dict:
    """[P7-1b-2] 운영 DB 고객사·배송지 이름 (표시용 — 실패해도 목록은 보여줌)."""
    out: dict = {"addr": {}, "acc": {}}
    try:
        with get_engine().connect() as conn:
            if addr_ids:
                for r in conn.execute(text(SQL_ADDR_NAMES).bindparams(bindparam("ids", expanding=True)),
                                      {"ids": sorted(int(x) for x in addr_ids)}).mappings():
                    out["addr"][int(r["id"])] = dict(r)
            acc = {int(x) for x in acc_ids} | {int(a["account_id"]) for a in out["addr"].values() if a.get("account_id")}
            if acc:
                for r in conn.execute(text(SQL_ACC_NAMES).bindparams(bindparam("ids", expanding=True)),
                                      {"ids": sorted(acc)}).mappings():
                    out["acc"][int(r["id"])] = r["name"]
    except Exception:  # noqa: BLE001
        logger.exception("고객사·배송지 이름 조회 실패")
    return out


def rows_of(frm: date, to: date, memo_norm: str) -> list[dict]:
    """한 메모 묶음의 환불 건 (건별 지정용) + 고객사·배송지 이름."""
    check_range(frm, to)
    key = calc.norm(memo_norm)
    rows = [r for r in rfs.classify_rows(rfs.recent_refund_rows(frm, to)[0]) if calc.norm(r["memo"]) == key]
    nm = _names({r["address_id"] for r in rows if r.get("address_id")},
                {r["account_id"] for r in rows if r.get("account_id")})
    for r in rows:
        a = nm["addr"].get(int(r["address_id"])) if r.get("address_id") else None
        acc_id = r.get("account_id") or (a or {}).get("account_id")
        r["address_name"] = (a or {}).get("name")
        r["account_name"] = nm["acc"].get(int(acc_id)) if acc_id else None
    return rows


def preview(frm: date, to: date, add: dict | None, remove_id: int | None) -> dict:
    """키워드 1개 추가/삭제 시 분류가 바뀌는 건 (저장 안 함)."""
    check_range(frm, to)
    if add is None and remove_id is None:
        raise ValueError("추가할 키워드나 삭제할 키워드를 지정하세요")
    cats = dash_db.rows("SELECT id, major, name, sort, active FROM refund_categories")
    kws = dash_db.rows("SELECT id, category_id, keyword, kind FROM refund_keywords")
    add_row = None
    if add is not None:
        kw, kind = norm_keyword(add.get("keyword"), add.get("kind"))
        if not any(int(c["id"]) == int(add["category_id"]) for c in cats):
            raise ValueError("카테고리를 찾을 수 없습니다")
        add_row = {"category_id": int(add["category_id"]), "keyword": kw, "kind": kind}
    if remove_id is not None and not any(int(k["id"]) == int(remove_id) for k in kws):
        raise ValueError("키워드를 찾을 수 없습니다")
    cats2, kws2 = calc.apply_keyword_change(cats, kws, add=add_row, remove_id=remove_id)
    memo_over, row_over = rfs.load_overrides()
    return calc.change_impact(rfs.recent_refund_rows(frm, to)[0], calc.build_taxonomy(cats, kws),
                              calc.build_taxonomy(cats2, kws2), memo_over, row_over)


# ---------------------------------------------------------------- 지정 (건별 > 메모 묶음 > 자동) + [P7-1b-2] 변경 기록·되돌리기
# 지정은 분류 규칙일 뿐 원본(order-details)은 바꾸지 않는다. 지정·해제는 모두 refund_override_log에 전/후로 남는다.
SQL_LOG = """
INSERT INTO refund_override_log (target, target_key, sample_memo, before_category_id, after_category_id,
    before_name, after_name, changed_by)
VALUES (:t, :k, :s, CAST(:b AS INTEGER), CAST(:a AS INTEGER),
    (SELECT name FROM refund_categories WHERE id = CAST(:b AS INTEGER)),
    (SELECT name FROM refund_categories WHERE id = CAST(:a AS INTEGER)), :e)
"""


def _current(conn, target: str, key: str) -> int | None:
    if target == "memo":
        r = conn.execute(text("SELECT category_id FROM refund_memo_overrides WHERE memo_norm = :k FOR UPDATE"),
                         {"k": key}).first()
    else:
        r = conn.execute(text("SELECT category_id FROM refund_row_overrides WHERE detail_id = :k FOR UPDATE"),
                         {"k": int(key)}).first()
    return None if r is None else int(r[0])


def _check_active(conn, cid: int) -> None:
    r = conn.execute(text("SELECT name, active FROM refund_categories WHERE id = :i"), {"i": int(cid)}).first()
    if r is None:
        raise ValueError("카테고리를 찾을 수 없습니다")
    if not r[1]:
        raise ValueError(f"'{r[0]}'은(는) 꺼진 카테고리입니다 — 먼저 켜세요")


def _apply(conn, target: str, key: str, cid: int | None, sample: str | None, email: str) -> None:
    """지정(cid) 또는 해제(None) + 기록 1줄. 같은 상태로의 변경은 거부."""
    before = _current(conn, target, key)
    if before == cid:
        raise ValueError("지정 내역이 없습니다" if cid is None else "이미 같은 카테고리로 지정되어 있습니다")
    if cid is not None:
        _check_active(conn, cid)
    if target == "memo":
        if cid is None:
            conn.execute(text("DELETE FROM refund_memo_overrides WHERE memo_norm = :k"), {"k": key})
        else:
            conn.execute(text("""INSERT INTO refund_memo_overrides (memo_norm, category_id, sample_memo, updated_by)
                VALUES (:k, :c, :s, :e)
                ON CONFLICT (memo_norm) DO UPDATE SET category_id = EXCLUDED.category_id,
                    sample_memo = COALESCE(EXCLUDED.sample_memo, refund_memo_overrides.sample_memo),
                    updated_by = EXCLUDED.updated_by, updated_at = NOW()"""),
                         {"k": key, "c": int(cid), "s": sample, "e": email})
    elif cid is None:
        conn.execute(text("DELETE FROM refund_row_overrides WHERE detail_id = :k"), {"k": int(key)})
    else:
        conn.execute(text("""INSERT INTO refund_row_overrides (detail_id, category_id, memo_at_set, updated_by)
            VALUES (:k, :c, :s, :e)
            ON CONFLICT (detail_id) DO UPDATE SET category_id = EXCLUDED.category_id,
                memo_at_set = COALESCE(EXCLUDED.memo_at_set, refund_row_overrides.memo_at_set),
                updated_by = EXCLUDED.updated_by, updated_at = NOW()"""),
                     {"k": int(key), "c": int(cid), "s": sample, "e": email})
    conn.execute(text(SQL_LOG), {"t": target, "k": str(key), "s": sample, "b": before, "a": cid, "e": email})


def overrides() -> dict:
    memo = dash_db.rows("""SELECT o.memo_norm, o.sample_memo, o.category_id, c.name AS category, c.active,
            o.updated_by, o.updated_at
        FROM refund_memo_overrides o JOIN refund_categories c ON c.id = o.category_id
        ORDER BY o.updated_at DESC""")
    row = dash_db.rows("""SELECT o.detail_id, o.memo_at_set, o.category_id, c.name AS category, c.active,
            f.work_date, f.qty, f.amount_vat, o.updated_by, o.updated_at
        FROM refund_row_overrides o JOIN refund_categories c ON c.id = o.category_id
        LEFT JOIN fact_refund f ON f.detail_id = o.detail_id
        ORDER BY o.updated_at DESC""")
    return {"memo": memo, "row": row}


def set_memo_override(memo, category_id: int, email: str) -> str:
    key = calc.norm(memo)
    if not key:
        raise ValueError("빈 메모는 묶음 지정을 할 수 없습니다 — 건별로 지정하세요")
    with get_dash_engine().begin() as conn:
        _apply(conn, "memo", key, int(category_id), (memo or "").strip()[:200], email)
    return key


def clear_memo_override(memo_norm: str, email: str) -> None:
    key = calc.norm(memo_norm)
    with get_dash_engine().begin() as conn:
        r = conn.execute(text("SELECT sample_memo FROM refund_memo_overrides WHERE memo_norm = :k"), {"k": key}).first()
        _apply(conn, "memo", key, None, r[0] if r else None, email)


def _fresh_memo(detail_id: int) -> str:
    """[P7-1f] 아직 저장 안 된 환불 건(오늘·어제 등) — 최근 FRESH_DAYS일 원본에서 메모를 찾는다."""
    today = datetime.now(KST).date()
    for r in rfs.fresh_refund_rows(today - timedelta(days=rfs.FRESH_DAYS - 1), today):
        if int(r["detail_id"]) == detail_id:
            return r["memo"]
    raise ValueError("환불 건을 찾을 수 없습니다")


def set_row_override(detail_id: int, category_id: int, email: str) -> None:
    hit = dash_db.rows("SELECT memo FROM fact_refund WHERE detail_id = :i LIMIT 1", {"i": int(detail_id)})
    memo = hit[0]["memo"] if hit else _fresh_memo(int(detail_id))
    with get_dash_engine().begin() as conn:
        _apply(conn, "row", str(int(detail_id)), int(category_id), memo, email)


def clear_row_override(detail_id: int, email: str) -> None:
    with get_dash_engine().begin() as conn:
        r = conn.execute(text("SELECT memo_at_set FROM refund_row_overrides WHERE detail_id = :i"),
                         {"i": int(detail_id)}).first()
        _apply(conn, "row", str(int(detail_id)), None, r[0] if r else None, email)


def history(limit: int = 200) -> list[dict]:
    return dash_db.rows("""SELECT id, target, target_key, sample_memo, before_category_id, after_category_id,
            before_name, after_name, changed_by, changed_at
        FROM refund_override_log ORDER BY changed_at DESC, id DESC LIMIT :n""",
                        {"n": max(1, min(int(limit), 1000))})


def undo(log_id: int, email: str) -> None:
    """기록 1줄을 되돌림(변경 전 상태로 다시 적용, 이것도 기록됨). 그 뒤에 또 바뀐 대상은 거부."""
    with get_dash_engine().begin() as conn:
        lg = conn.execute(text("""SELECT target, target_key, sample_memo, before_category_id, after_category_id
            FROM refund_override_log WHERE id = :i"""), {"i": int(log_id)}).mappings().first()
        if lg is None:
            raise ValueError("변경 기록을 찾을 수 없습니다")
        if _current(conn, lg["target"], lg["target_key"]) != lg["after_category_id"]:
            raise ValueError("이 기록 이후에 다시 변경되었습니다 — 위쪽(최근) 기록부터 되돌리세요")
        _apply(conn, lg["target"], lg["target_key"], lg["before_category_id"], lg["sample_memo"], email)
