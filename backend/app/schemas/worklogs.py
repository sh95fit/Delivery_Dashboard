from datetime import date, time
from typing import Literal

from pydantic import BaseModel, Field, model_validator

# 휴무 사유 (관리용, 근무표 엑셀에는 넣지 않음). 화면 표시는 frontend/src/api/worklogs.ts OFF_REASONS
OffReason = Literal["annual", "sick", "personal", "factory", "holiday", "other"]
EndModeIn = Literal["return", "last_stop", "contract"]   # [P8-0b-1b-2] contract = 계약 따름


class WorkLogItem(BaseModel):
    worker_id: int
    punch_in: time | None = None          # 지문 출근 (비우면 지정 출근)
    clock_out: time                       # 지문 퇴근
    break_min: int | None = Field(default=None, ge=0, le=600)   # 비우면 계약 휴게
    manager_id: int | None = None         # 그날만 다른 계정을 쓴 경우 (NULL = 고정 계정)
    ride_along: bool = False              # [S2-P4e] 동승 (인건비는 manager_id 계정, 담당·차량 판정 제외)    
    early_ok: bool = False                # [S2-P4d-1b] 조기 출근 인정 (그날만 지문 시각 그대로)    
    end_mode: EndModeIn | None = None   # [P8-0b-1b-2] 그날 퇴근 방식 (None = 기존 유지)
    memo: str | None = Field(default=None, max_length=200)


class WorkDayIn(BaseModel):
    items: list[WorkLogItem] = Field(min_length=1, max_length=200)


class WorkLogDay(BaseModel):
    """사람별 입력 (월 표 팝업): 한 사람의 여러 날."""
    work_date: date
    punch_in: time | None = None
    clock_out: time
    break_min: int | None = Field(default=None, ge=0, le=600)
    manager_id: int | None = None
    ride_along: bool = False              # [S2-P4e] 동승 (인건비는 manager_id 계정, 담당·차량 판정 제외)    
    early_ok: bool = False                # [S2-P4d-1b] 조기 출근 인정 (그날만 지문 시각 그대로)    
    end_mode: EndModeIn | None = None   # [P8-0b-1b-2] 그날 퇴근 방식 (None = 기존 유지)
    memo: str | None = Field(default=None, max_length=200)


class WorkOffDay(BaseModel):
    work_date: date
    reason: OffReason
    memo: str | None = Field(default=None, max_length=200)


class WorkPersonIn(BaseModel):
    items: list[WorkLogDay] = Field(default_factory=list, max_length=31)
    delete_ids: list[int] = Field(default_factory=list, max_length=31)
    offs: list[WorkOffDay] = Field(default_factory=list, max_length=31)          # 휴무 지정·사유 수정
    off_delete_ids: list[int] = Field(default_factory=list, max_length=31)       # 휴무 해제

    @model_validator(mode="after")
    def _not_empty(self):
        if not (self.items or self.delete_ids or self.offs or self.off_delete_ids):
            raise ValueError("저장하거나 삭제할 기록이 없습니다")
        return self


class WorkOffBulkIn(BaseModel):
    """월 표 날짜 머리글: 하루 × 여러 사람 휴무 지정(reason) / 해제(reason=None)"""
    worker_ids: list[int] = Field(min_length=1, max_length=200)
    reason: OffReason | None = None
    memo: str | None = Field(default=None, max_length=200)


class WorkOffPair(BaseModel):
    work_date: date
    worker_id: int


class WorkOffMultiIn(BaseModel):
    """[S2-P4d-3] 여러 날짜 × 여러 사람 휴무 지정(reason) / 해제(reason=None). 화면이 적용할 (날짜, 인력) 쌍을 골라 보냄"""
    items: list[WorkOffPair] = Field(min_length=1, max_length=3000)
    reason: OffReason | None = None
    memo: str | None = Field(default=None, max_length=200)


class MonthCloseIn(BaseModel):
    month: date                                             # 그 달 1일
    memo: str | None = Field(default=None, max_length=200)


class MonthReopenIn(BaseModel):
    month: date
    reason: str = Field(min_length=2, max_length=200)       # 해제 사유 필수
