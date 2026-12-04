"""[D1] 중식/석식 분리 공통 규칙 — 상품 ID·기준일은 이 파일 한 곳에서만 정의한다.

운영 DB 확인(2026-12-02)
- products.meal_type: 구 석식 2·30·31도 'lunch' → 상품 식사 속성은 ID로 판정
- 2≡35(가정식) · 31≡37(프레시밀) · 30≡36(라이트밀) = 같은 상품 (11/30부터 신 ID)
- delivery.meal_type: 11/30부터 lunch/dinner, 이전은 전량 lunch
- orders.delivery_id = delivery.id (11/23~12/02 전량 연결 확인)
"""
from __future__ import annotations

from datetime import date

MEAL_SPLIT_FROM = date(2026, 11, 30)   # delivery.meal_type 분리 시작
INC_V2_FROM = date(2026, 12, 1)        # 인센티브 새 규칙 (배송 건 연결·석식 분리·파일럿 합산·혼합 배송)

# product_id → (라인업 키, 식사, 표시명). 새 상품은 여기 한 줄만 추가
PRODUCTS: dict[int, tuple[str, str, str]] = {
    4: ("gajung", "lunch", "가정식"),
    23: ("fresh", "lunch", "프레시밀"),
    29: ("light", "lunch", "라이트밀"),
    21: ("pilot", "lunch", "파일럿 가정식"),
    2: ("gajung", "dinner", "가정식"),
    35: ("gajung", "dinner", "가정식"),
    31: ("fresh", "dinner", "프레시밀"),
    37: ("fresh", "dinner", "프레시밀"),
    30: ("light", "dinner", "라이트밀"),
    36: ("light", "dinner", "라이트밀"),
}


def ids(lineup: str | None = None, meal: str | None = None) -> tuple[int, ...]:
    return tuple(sorted(pid for pid, (lu, m, _) in PRODUCTS.items()
                        if (lineup is None or lu == lineup) and (meal is None or m == meal)))


def dinner_ids(lineup: str) -> tuple[int, ...]:
    return ids(lineup, "dinner")


DINNER_IDS = ids(meal="dinner")

# [D2-c12] 라인업별 '전체' 보기 이름 (같은 라인업의 중식·석식·구 ID 합산)
LINEUP_LABELS = {"gajung": "가정식 도시락", "fresh": "프레시밀", "light": "라이트밀", "pilot": "파일럿 가정식"}
