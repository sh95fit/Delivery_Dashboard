"""[P7-1a] 환불 사유 관리 요청 본문."""
from datetime import date

from pydantic import BaseModel, Field


class MajorIn(BaseModel):
    """[P7-1d] 대분류"""
    name: str
    sort: int = 0


class CategoryIn(BaseModel):
    major_id: int                   # [P7-1d] 대분류는 목록에서 선택 (자유 입력 X)
    name: str
    sort: int = 0
    active: bool = True


class KeywordIn(BaseModel):
    category_id: int
    keyword: str
    kind: str = "contains"          # contains 포함 | exact 일치 | exclude 제외


class PreviewIn(BaseModel):
    from_date: date = Field(alias="from")
    to_date: date = Field(alias="to")
    add: KeywordIn | None = None
    remove_id: int | None = None


class MemoOverrideIn(BaseModel):
    memo: str
    category_id: int


class RowOverrideIn(BaseModel):
    category_id: int
