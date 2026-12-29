"""[P9-1] 신규 배송지 시뮬레이션 API — 권한: simulation R (permissions.RULES). 저장 없음."""
from datetime import date as date_type
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.deps import guard, require_admin
from app.services import sim_service as svc

router = APIRouter(prefix="/simulation", tags=["simulation"])


@router.get("/geocode")
def get_geocode(q: str = Query(...), _: str = Depends(require_admin)):
    return guard(svc.geocode, q, fail="주소 검색 실패")


@router.get("/base")
def get_base(kind: str = Query("all"), from_date: Optional[date_type] = Query(None, alias="from"),
             to_date: Optional[date_type] = Query(None, alias="to"), weekdays: Optional[str] = Query(None),
             meal: str = Query("lunch"), _: str = Depends(require_admin)):
    return guard(svc.base, kind, from_date, to_date, weekdays, meal, fail="기준 배송지 조회 실패")


class EvalIn(BaseModel):
    kind: str = "all"
    from_: Optional[str] = None
    to: Optional[str] = None
    weekdays: Optional[List[int]] = None
    meal: str = "lunch"
    cands: List[dict[str, Any]]

    class Config:
        fields = {"from_": "from"}
        allow_population_by_field_name = True


@router.post("/evaluate")   # 계산만 (저장 없음) — simulation R
def post_evaluate(body: EvalIn, _: str = Depends(require_admin)):
    d = body.dict()
    d["from"] = d.pop("from_", None)
    return guard(svc.evaluate, d, fail="시뮬레이션 계산 실패")
