"""[P7-1a] 환불 사유 관리 API — 권한: 매출 관리(sales). 조회·미리보기 R, 편집 U (permissions.RULES)."""
from datetime import date as date_type

from fastapi import APIRouter, Depends, Query

from app.deps import guard, require_admin
from app.schemas.refund_reason import CategoryIn, KeywordIn, MajorIn, MemoOverrideIn, PreviewIn, RowOverrideIn
from app.services import refund_reason_service as svc

router = APIRouter(prefix="/refund-reasons", tags=["refund-reasons"])


@router.get("/taxonomy")
def get_taxonomy(_: str = Depends(require_admin)):
    return guard(svc.taxonomy, fail="환불 사유 조회 실패")


@router.post("/categories")
def create_category(body: CategoryIn, email: str = Depends(require_admin)):
    new_id = guard(svc.create_category, body.major_id, body.name, body.sort, email, fail="카테고리 추가 실패")
    return {"ok": True, "id": new_id}


@router.put("/categories/{cid}")
def update_category(cid: int, body: CategoryIn, email: str = Depends(require_admin)):
    guard(svc.update_category, cid, body.major_id, body.name, body.sort, body.active, email, fail="카테고리 수정 실패")
    return {"ok": True}


# [P7-1d] 대분류 관리 (권한: refund-reasons 쓰기 = sales U)
@router.post("/majors")
def create_major(body: MajorIn, email: str = Depends(require_admin)):
    new_id = guard(svc.create_major, body.name, body.sort, email, fail="대분류 추가 실패")
    return {"ok": True, "id": new_id}


@router.put("/majors/{mid}")
def update_major(mid: int, body: MajorIn, email: str = Depends(require_admin)):
    guard(svc.update_major, mid, body.name, body.sort, email, fail="대분류 수정 실패")
    return {"ok": True}


@router.delete("/majors/{mid}")
def delete_major(mid: int, email: str = Depends(require_admin)):
    guard(svc.delete_major, mid, email, fail="대분류 삭제 실패")
    return {"ok": True}


@router.post("/keywords")
def add_keyword(body: KeywordIn, email: str = Depends(require_admin)):
    new_id = guard(svc.add_keyword, body.category_id, body.keyword, body.kind, email, fail="키워드 추가 실패")
    return {"ok": True, "id": new_id}


@router.delete("/keywords/{kid}")
def delete_keyword(kid: int, email: str = Depends(require_admin)):
    guard(svc.delete_keyword, kid, email, fail="키워드 삭제 실패")
    return {"ok": True}


@router.get("/groups")
def get_groups(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
               _: str = Depends(require_admin)):
    return guard(svc.groups, from_date, to_date, fail="환불 메모 묶음 조회 실패")


@router.get("/rows")
def get_rows(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
             memo_norm: str = Query(""), _: str = Depends(require_admin)):
    return {"items": guard(svc.rows_of, from_date, to_date, memo_norm, fail="환불 건 조회 실패")}


@router.post("/preview")
def preview(body: PreviewIn, _: str = Depends(require_admin)):
    add = body.add.model_dump() if body.add else None
    return guard(svc.preview, body.from_date, body.to_date, add, body.remove_id, fail="변경 미리보기 실패")


@router.get("/overrides")
def get_overrides(_: str = Depends(require_admin)):
    return guard(svc.overrides, fail="지정 내역 조회 실패")


@router.put("/memo-overrides")
def set_memo_override(body: MemoOverrideIn, email: str = Depends(require_admin)):
    key = guard(svc.set_memo_override, body.memo, body.category_id, email, fail="메모 묶음 지정 실패")
    return {"ok": True, "memo_norm": key}


@router.delete("/memo-overrides")
def clear_memo_override(memo_norm: str = Query(..., min_length=1), email: str = Depends(require_admin)):
    guard(svc.clear_memo_override, memo_norm, email, fail="메모 묶음 지정 해제 실패")
    return {"ok": True}


@router.put("/row-overrides/{detail_id}")
def set_row_override(detail_id: int, body: RowOverrideIn, email: str = Depends(require_admin)):
    guard(svc.set_row_override, detail_id, body.category_id, email, fail="건별 지정 실패")
    return {"ok": True}


@router.delete("/row-overrides/{detail_id}")
def clear_row_override(detail_id: int, email: str = Depends(require_admin)):
    guard(svc.clear_row_override, detail_id, email, fail="건별 지정 해제 실패")
    return {"ok": True}


# [P7-1b-2] 지정 변경 기록 · 되돌리기
@router.get("/history")
def get_history(limit: int = Query(200, ge=1, le=1000), _: str = Depends(require_admin)):
    return {"items": guard(svc.history, limit, fail="변경 기록 조회 실패")}


@router.post("/history/{log_id}/undo")
def undo_history(log_id: int, email: str = Depends(require_admin)):
    guard(svc.undo, log_id, email, fail="되돌리기 실패")
    return {"ok": True}
