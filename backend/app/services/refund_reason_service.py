"""[P7-1a] 환불 사유 관리 — 카테고리·키워드 편집, 메모 묶음·건별 지정, 변경 미리보기.

- 권한: 매출 관리(sales). 조회·미리보기 = R, 편집 = U (permissions.RULES)
- 분류는 저장하지 않는다 → 여기서 바꾼 규칙은 다음 조회부터 지난 데이터에도 바로 반영
- 카테고리는 지우지 않고 끈다(active=false). 지우면 지정 내역이 CASCADE로 함께 사라짐
"""
from __future__ import annotations

import logging
from datetime import date

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import get_dash_engine
from app.services import dash_db
from app.services import revenue_facts_calc as calc
from app.services import revenue_facts_service as rfs

logger = logging.getLogger("refund_reason")

KINDS = ("contains", "exact", "exclude")
RESERVED = {calc.UNCLASSIFIED[1], calc.MULTI[1]}


# ---------------------------------------------------------------- 입력 정리 (DB 없음 → 테스트 대상)
def norm_category(major, name, sort) -> dict:
    major, name = (major or "").strip(), (name or "").strip()
    if not 1 <= len(major) <= 10:
        raise ValueError("대분류는 1~10자로 입력하세요")
    if not 1 <= len(name) <= 20:
        raise ValueError("카테고리 이름은 1~20자로 입력하세요")
    if name in RESERVED:
        raise ValueError(f"'{name}'은(는) 시스템이 쓰는 이름입니다")
    try:
        sort = int(sort)
    except (TypeError, ValueError):
        raise ValueError("순서는 숫자로 입력하세요") from None
    if not 0 <= sort <= 9999:
        raise ValueError("순서는 0~9999 사이로 입력하세요")
    return {"major": major, "name": name, "sort": sort}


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
    cats = dash_db.rows("""SELECT id, major, name, sort, active, updated_by, updated_at
        FROM refund_categories ORDER BY sort, id""")
    kws = dash_db.rows("""SELECT id, category_id, keyword, kind, updated_by, updated_at
        FROM refund_keywords ORDER BY kind, id""")
    by = {c["id"]: {**c, "keywords": []} for c in cats}
    for k in kws:
        if k["category_id"] in by:
            by[k["category_id"]]["keywords"].append(k)
    return {"categories": list(by.values()), "kinds": list(KINDS)}


def create_category(major, name, sort, email: str) -> int:
    v = norm_category(major, name, sort)
    return _insert("""INSERT INTO refund_categories (major, name, sort, updated_by)
        VALUES (:major, :name, :sort, :e) RETURNING id""", {**v, "e": email})


def update_category(cid: int, major, name, sort, active: bool, email: str) -> None:
    v = norm_category(major, name, sort)
    n = _exec("""UPDATE refund_categories SET major = :major, name = :name, sort = :sort, active = :active,
            updated_by = :e, updated_at = NOW() WHERE id = :i""",
              {**v, "active": bool(active), "e": email, "i": int(cid)})
    if n == 0:
        raise ValueError("카테고리를 찾을 수 없습니다")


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
    rows = rfs.classified_refunds(frm, to)
    return {
        "items": calc.memo_groups(rows),
        "total": {"n": len(rows), "amount_vat": sum(int(r["amount_vat"] or 0) for r in rows)},
        "left": sum(1 for r in rows if r["kind"] in ("none", "multi")),
        "live": live, "failed": failed,
    }


def rows_of(frm: date, to: date, memo_norm: str) -> list[dict]:
    """한 메모 묶음의 환불 건 (건별 지정용)."""
    check_range(frm, to)
    key = calc.norm(memo_norm)
    return [r for r in rfs.classified_refunds(frm, to) if calc.norm(r["memo"]) == key]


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
    return calc.change_impact(rfs.refund_fact_rows(frm, to), calc.build_taxonomy(cats, kws),
                              calc.build_taxonomy(cats2, kws2), memo_over, row_over)


# ---------------------------------------------------------------- 지정 (건별 > 메모 묶음 > 자동)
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
    _category(category_id, active_only=True)
    _exec("""INSERT INTO refund_memo_overrides (memo_norm, category_id, sample_memo, updated_by)
        VALUES (:m, :c, :s, :e)
        ON CONFLICT (memo_norm) DO UPDATE SET category_id = EXCLUDED.category_id,
            sample_memo = EXCLUDED.sample_memo, updated_by = EXCLUDED.updated_by, updated_at = NOW()""",
          {"m": key, "c": int(category_id), "s": (memo or "").strip()[:200], "e": email})
    return key


def clear_memo_override(memo_norm: str, email: str) -> None:
    if _exec("DELETE FROM refund_memo_overrides WHERE memo_norm = :m", {"m": calc.norm(memo_norm)}) == 0:
        raise ValueError("지정 내역이 없습니다")
    logger.info("메모 묶음 지정 해제 %s by %s", memo_norm, email)


def set_row_override(detail_id: int, category_id: int, email: str) -> None:
    _category(category_id, active_only=True)
    hit = dash_db.rows("SELECT memo FROM fact_refund WHERE detail_id = :i LIMIT 1", {"i": int(detail_id)})
    if not hit:
        raise ValueError("환불 건을 찾을 수 없습니다 (아직 저장되지 않은 날짜일 수 있습니다)")
    _exec("""INSERT INTO refund_row_overrides (detail_id, category_id, memo_at_set, updated_by)
        VALUES (:i, :c, :m, :e)
        ON CONFLICT (detail_id) DO UPDATE SET category_id = EXCLUDED.category_id,
            memo_at_set = EXCLUDED.memo_at_set, updated_by = EXCLUDED.updated_by, updated_at = NOW()""",
          {"i": int(detail_id), "c": int(category_id), "m": hit[0]["memo"], "e": email})


def clear_row_override(detail_id: int, email: str) -> None:
    if _exec("DELETE FROM refund_row_overrides WHERE detail_id = :i", {"i": int(detail_id)}) == 0:
        raise ValueError("지정 내역이 없습니다")
    logger.info("건별 지정 해제 %s by %s", detail_id, email)
