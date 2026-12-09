"""[P7-1c] 매출 관리 API — 권한: 매출 관리(sales) R (permissions.RULES). 화면은 P7-2."""
from datetime import date as date_type

from fastapi import APIRouter, Depends, Query

from app.deps import guard, require_admin
from app.services import sales_service as svc

router = APIRouter(prefix="/sales", tags=["sales"])


@router.get("/overview")
def get_overview(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                 gran: str = Query("day"), meal: str = Query("all"),
                 cmp_from: date_type | None = Query(None), cmp_to: date_type | None = Query(None),
                 _: str = Depends(require_admin)):
    return guard(svc.overview, from_date, to_date, gran, meal, cmp_from, cmp_to, fail="매출 추이 조회 실패")


@router.get("/breakdown")
def get_breakdown(dim: str = Query(...),
                  from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                  meal: str = Query("all"),
                  cmp_from: date_type | None = Query(None), cmp_to: date_type | None = Query(None),
                  _: str = Depends(require_admin)):
    return guard(svc.breakdown, from_date, to_date, dim, meal, cmp_from, cmp_to, fail="기준별 매출 조회 실패")


@router.get("/refunds")
def get_refunds(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                gran: str = Query("week"), _: str = Depends(require_admin)):
    return guard(svc.refunds, from_date, to_date, gran, fail="환불 분석 조회 실패")


@router.get("/impact")      # [P7-2b-3] 매출 영향 내역 · 상품별 매출 (전 상품)
def get_impact(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
               meal: str = Query("all"), gran: str = Query("month"), _: str = Depends(require_admin)):
    return guard(svc.impact, from_date, to_date, meal, gran, fail="매출 영향 내역 조회 실패")


@router.get("/impact/rows")
def get_impact_rows(kind: str = Query(...),
                    from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                    meal: str = Query("all"), account_id: int | None = Query(None),
                    offset: int = Query(0), limit: int = Query(50), _: str = Depends(require_admin)):
    return guard(svc.impact_rows, from_date, to_date, kind, meal, account_id, offset, limit,
                 fail="매출 영향 행 조회 실패")


@router.get("/impact")      # [P7-2b-3] 매출 영향 내역 · 상품별 매출 (전 상품)
def get_impact(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
               meal: str = Query("all"), gran: str = Query("month"), _: str = Depends(require_admin)):
    return guard(svc.impact, from_date, to_date, meal, gran, fail="매출 영향 내역 조회 실패")


@router.get("/impact/rows")
def get_impact_rows(kind: str = Query(...),
                    from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                    meal: str = Query("all"), account_id: int | None = Query(None),
                    offset: int = Query(0), limit: int = Query(50), _: str = Depends(require_admin)):
    return guard(svc.impact_rows, from_date, to_date, kind, meal, account_id, offset, limit,
                 fail="매출 영향 행 조회 실패")
