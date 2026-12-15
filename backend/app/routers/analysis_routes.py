"""[P8-a-1] 매출·비용 분석 API — 권한: analysis R (permissions.RULES)."""
from datetime import date as date_type

from fastapi import APIRouter, Depends, Query

from app.deps import guard, require_admin
from app.services import analysis_service as svc

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.get("/overview")
def get_overview(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                 meal: str = Query("all"), _: str = Depends(require_admin)):
    return guard(svc.overview, from_date, to_date, meal, fail="분석 조회 실패")


@router.get("/breakdown")
def get_breakdown(dim: str = Query(...),
                  from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                  meal: str = Query("all"), _: str = Depends(require_admin)):
    return guard(svc.breakdown, from_date, to_date, dim, meal, fail="분석 순위 조회 실패")


@router.get("/account")
def get_account_detail(account_id: int = Query(...),
                       from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                       meal: str = Query("all"), _: str = Depends(require_admin)):
    """[P8-a-3] 고객사 직접비 산정 근거 (배송 건별 시간·비용·표시)."""
    return guard(svc.account_detail, from_date, to_date, account_id, meal, fail="고객사 비용 근거 조회 실패")

