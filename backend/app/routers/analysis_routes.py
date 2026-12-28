"""[P8-a-1] 매출·비용 분석 API — 권한: analysis R (permissions.RULES)."""
from datetime import date as date_type

from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.deps import guard, require_admin
from app.services import analysis_service as svc
from app.services import analysis_explain   # [P8-a-20]
from app.services import analysis_map   # [P8-b-1]
from app.services import analysis_links   # [P8-b-1c]
from app.services import analysis_route   # [P8-b-2d]
from app.services import analysis_route_area   # [P8-b-2j-8]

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


@router.get("/explain")   # [P8-a-20] 산출 상세 — 금액 = 분석 화면 그대로 + 구성·상한 이동·빠진 날·입력 경고·검산
def get_explain(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                _: str = Depends(require_admin)):
    return guard(analysis_explain.explain, from_date, to_date, fail="분석 산출 상세 조회 실패")


@router.get("/map")   # [P8-b-1] 매출·비용 지도 — 배송지 점·격자·노선 (금액 = 고객사 순위 기준)
def get_map(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
            meal: str = Query("all"), est: bool = Query(False), _: str = Depends(require_admin)):
    return guard(analysis_map.map_view, from_date, to_date, meal, est, fail="지도 조회 실패")


@router.get("/route")   # [P8-b-2d] 노선 일자별 경로·비용 순위·비싼 이유 (day = 그날 실제 경로)
def get_route(manager: int = Query(...), from_date: date_type = Query(..., alias="from"),
              to_date: date_type = Query(..., alias="to"), day: Optional[date_type] = Query(None),
              paths: Optional[str] = Query(None), _: str = Depends(require_admin)):
    if paths:   # [P8-b-2i] 선택 일자 도로 경로만 (쉼표 구분, 최대 10일)
        return guard(analysis_route.route_paths, from_date, to_date, manager, paths, fail="노선 경로 조회 실패")
    return guard(analysis_route.route_view, from_date, to_date, manager, day, fail="노선 조회 실패")


@router.get("/route-areas")   # [P8-b-2j-8] 노선 영역 = 저장 도로 경로 기반 (출발 이동 구간 제외 · 자주 다닌 길)
def get_route_areas(from_date: date_type = Query(..., alias="from"), to_date: date_type = Query(..., alias="to"),
                    olat: Optional[float] = Query(None), olng: Optional[float] = Query(None),
                    support: Optional[str] = Query(None), _: str = Depends(require_admin)):   # [P8-b-2j-9] support = 대신·임시 노선 키 (쉼표)
    return guard(analysis_route_area.route_areas, from_date, to_date, olat, olng, support, fail="노선 영역 조회 실패")


class LinkIn(BaseModel):   # [P8-b-1c] 묶음 설정 — same 같은 고객사 · attach 부속 배송지 · keep 묶지 않음
    kind: str
    account_id: Optional[int] = None
    target_account_id: Optional[int] = None
    address_id: Optional[int] = None
    target_address_id: Optional[int] = None
    label: Optional[str] = None
    memo: Optional[str] = None


@router.get("/links")
def get_links(_: str = Depends(require_admin)):
    return guard(analysis_links.list_items, fail="묶음 설정 조회 실패")


@router.post("/links")
def add_link(body: LinkIn, email: str = Depends(require_admin)):   # analysis U
    return {"ok": True, "id": guard(analysis_links.add, body.kind, body.dict(), email, fail="묶음 설정 저장 실패")}


@router.delete("/links/{item_id}")
def delete_link(item_id: int, email: str = Depends(require_admin)):   # analysis U
    guard(analysis_links.remove, item_id, email, fail="묶음 설정 해제 실패")
    return {"ok": True}
