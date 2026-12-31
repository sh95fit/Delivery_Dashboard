"""[P9-1] 신규 배송지 시뮬레이션 API — 권한: simulation R (permissions.RULES). 저장 없음."""
from datetime import date as date_type
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.deps import guard, require_admin
from app.services import sim_service as svc

router = APIRouter(prefix="/simulation", tags=["simulation"])


@router.get("/geocode")
def get_geocode(q: str = Query(...), _: str = Depends(require_admin)):
    return guard(svc.geocode, q, fail="주소 검색 실패")


@router.get("/base")
def get_base(kind: str = Query("all"), from_date: Optional[date_type] = Query(None, alias="from"),
             to_date: Optional[date_type] = Query(None, alias="to"), weekdays: Optional[str] = Query(None),
             meal: str = Query("lunch"), regroup: bool = Query(True), drop_late: bool = Query(True),
             drop_ended: bool = Query(False), _: str = Depends(require_admin)):
    opts = {"regroup": regroup, "drop_late": drop_late, "drop_ended": drop_ended}   # [P9-4a]
    return guard(svc.base, kind, from_date, to_date, weekdays, meal, opts, fail="기준 배송지 조회 실패")


class EvalIn(BaseModel):
    """[P9-2] pydantic v2(requirements 2.13.5) — v1식 Config.fields는 v2에서 무시되어 본문 "from"이 버려졌음 → Field alias."""
    model_config = ConfigDict(populate_by_name=True)

    kind: str = "all"
    from_: Optional[str] = Field(None, alias="from")
    to: Optional[str] = None
    weekdays: Optional[List[int]] = None
    meal: str = "lunch"
    cands: List[dict[str, Any]]
    regroup: bool = True              # [P9-4a] 대신 운행 날 = 원래 노선 · 섞임 날 제외
    drop_late: bool = True            # 매번 늦는 배송지 희망 시각 판정 제외
    drop_ended: bool = False          # 이용 종료 후보(기간 마지막 7일 배송 없음) 빼고 판정
    min_ok: Optional[float] = None    # 조건: 지킨 날 비율 이상 (0~1)
    max_add: Optional[float] = None   # 조건: 추가 분 이하
    real: bool = True                 # [P9-4c] 실제 경로(NAVER) 반영 순위 (신규 3곳 이하)


@router.post("/evaluate")   # 계산만 (저장 없음) — simulation R
def post_evaluate(body: EvalIn, _: str = Depends(require_admin)):
    d = body.model_dump()
    d["from"] = d.pop("from_", None)
    return guard(svc.evaluate, d, fail="시뮬레이션 계산 실패")


class VerifyIn(BaseModel):
    """[P9-3] NAVER 길찾기 확인 — 신규 1곳 (mids 비우면 추천·기준별 1순위 최대 3노선)."""
    model_config = ConfigDict(populate_by_name=True)

    kind: str = "all"
    from_: Optional[str] = Field(None, alias="from")
    to: Optional[str] = None
    weekdays: Optional[List[int]] = None
    meal: str = "lunch"
    cand: dict[str, Any]
    regroup: bool = True              # [P9-4a] 대신 운행 날 = 원래 노선 · 섞임 날 제외
    drop_late: bool = True            # 매번 늦는 배송지 희망 시각 판정 제외
    drop_ended: bool = False          # 이용 종료 후보(기간 마지막 7일 배송 없음) 빼고 판정
    min_ok: Optional[float] = None    # 조건: 지킨 날 비율 이상 (0~1)
    max_add: Optional[float] = None   # 조건: 추가 분 이하
    mids: Optional[List[int]] = None


@router.post("/verify")   # [P9-3] NAVER 호출 소모(하루 SIM_VERIFY_DAILY) — simulation R
def post_verify(body: VerifyIn, _: str = Depends(require_admin)):
    d = body.model_dump()
    d["from"] = d.pop("from_", None)
    return guard(svc.verify, d, fail="길찾기 확인 실패")
