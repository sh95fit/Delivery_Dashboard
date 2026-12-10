"""[P7-2b-1] 판매 단가 → 가격 유형 판정 (순수 함수, DB 없음 → 단위 테스트 대상).

판정 순서 (2025-12~2026-12 판매 18.8만 행 확인, 미분류 1행)
  기준가 없음(products.price ≤ 0) → 기준가 → 계약(무료/할인/할증) → 무상 제공(0원·계약 없음)
  → 가격 규칙(price_rules: 50% 할인·프로모션가) → 이전 계약 단가(추정) → 특별 단가(기준가 초과) → 단가 조정
- 계약 단가 = account_product_policy (block=1 제외). 구 석식 2·31·30은 신 ID 35·37·36 계약도 찾음
- 이전 계약 단가(추정) = 계약 수정일 이전 판매 + 같은 고객사·상품·단가가 REPEAT_MIN회 이상 (이력 표 없음)
- 매출 영향 = (판매 단가 − 기준가) × 수량. 기준가 없음은 0 (비교 불가)
"""
from __future__ import annotations

from datetime import date, datetime

EQUIV = {2: 35, 31: 37, 30: 36}     # 구 석식 ID → 같은 상품의 신 ID (meal_rules와 같은 짝)
REPEAT_MIN = 3

LABELS = {
    "no_base": "기준가 없음", "base": "기준가",
    "contract_free": "계약 무료", "contract_disc": "계약 할인", "contract_up": "계약 할증",
    "free": "무상 제공", "rule": "가격 규칙", "prev_contract": "이전 계약 단가(추정)",
    "special": "특별 단가", "adjust": "단가 조정",
    "order_adjust": "주문 합계 보정",   # [P7-2d] 상품 행 합 ≠ 주문 합계 → 차이 행
}
ORDER = list(LABELS)


def policy_ids(product_id: int) -> tuple[int, ...]:
    e = EQUIV.get(product_id)
    return (product_id, e) if e else (product_id,)


def pick_policy(policies: dict[tuple[int, int], dict], account_id: int | None, product_id: int) -> dict | None:
    """{(account_id, product_id): {price, block, updated_at}} 에서 유효한 계약 (block=1 제외)."""
    if account_id is None:
        return None
    for pid in policy_ids(product_id):
        r = policies.get((int(account_id), pid))
        if r is not None and not r.get("block"):
            return r
    return None


def rule_price(rule: dict, base: int) -> int:
    v = float(rule["value"])
    return int(base * v + 0.5) if rule["mode"] == "ratio" else int(v)


def _as_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def classify(*, price, base, product_id: int, policy: dict | None = None, d: date | None = None,
             repeat: int = 0, rules=()) -> tuple[str, int | None]:
    """→ (유형 키, 맞은 가격 규칙 id 또는 None). rules는 sort 순서로 넘길 것."""
    price, base = int(price or 0), int(base or 0)
    if base <= 0:
        return "no_base", None
    if price == base:
        return "base", None
    if policy is not None and policy.get("price") is not None and price == int(policy["price"]):
        if price == 0:
            return "contract_free", None
        return ("contract_disc" if price < base else "contract_up"), None
    if price == 0:
        return "free", None
    for r in rules:
        if not r.get("active", True):
            continue
        ids = r.get("product_ids")
        if ids and product_id not in ids:
            continue
        if price == rule_price(r, base):
            return "rule", int(r["id"])
    upd = policy.get("updated_at") if policy else None
    if upd is not None and d is not None and d < _as_date(upd) and repeat >= REPEAT_MIN:
        return "prev_contract", None
    if price > base:
        return "special", None
    return "adjust", None


def impact(price, base, qty) -> int:
    """매출 영향(원, 단가 기준 그대로 — 부가세 제외는 호출 쪽에서 ex_vat)."""
    base = int(base or 0)
    return 0 if base <= 0 else (int(price or 0) - base) * int(qty or 0)
