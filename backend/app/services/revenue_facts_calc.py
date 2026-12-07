"""P7-0 매출 분석 스냅샷 — 순수 함수 (DB 없음 → 단위 테스트 대상).

숫자는 새로 계산하지 않는다. build_day() 결과(agg)와 환불 원본 행을 표 행으로 펼치기만 한다.
- 금액 = order-details.total_amount, 부가세 제외는 day_aggregate.ex_vat (build_day와 같은 함수)
- 환불 사유 = 환불 행(is_refund=1) memo만. 판매 행 memo는 다른 용도
- 권역 = addresses.street_address 앞 두 단어 (시도 + 구/시/군)
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from app.services.day_aggregate import KST, ex_vat

# ---------------------------------------------------------------- 권역
_SIDO_LONG = {
    "서울특별시": "서울", "서울시": "서울", "인천광역시": "인천", "인천시": "인천",
    "부산광역시": "부산", "대구광역시": "대구", "광주광역시": "광주", "대전광역시": "대전",
    "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기",
    "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북", "충청남도": "충남",
    "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
    "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주",
}
SIDO = frozenset(_SIDO_LONG.values())
_GU_END = ("구", "시", "군")


def region_of(street: str | None) -> tuple[str | None, str | None]:
    """'서울 강남구 ...' → ('서울', '강남구'), '경기 성남시 분당구 ...' → ('경기', '성남시'). 못 읽으면 (None, None)."""
    toks = (street or "").split()
    if len(toks) < 2:
        return None, None
    sido = _SIDO_LONG.get(toks[0], toks[0])
    if sido not in SIDO:
        return None, None
    return sido, (toks[1] if toks[1].endswith(_GU_END) else None)


# ---------------------------------------------------------------- 환불 사유
UNCLASSIFIED = ("미분류", "미분류")

# 기본 규칙 (2026-08~12 환불 memo 49종 149건 기준). 운영 중 수정은 refund_reason_rules 테이블에서
DEFAULT_RULES: tuple[dict, ...] = (
    {"priority": 10,  "pattern": r"지연",                                         "major": "배송", "minor": "배송지연"},
    {"priority": 20,  "pattern": r"배송\s*누락|전구성\s*누락",                     "major": "배송", "minor": "배송 누락"},
    {"priority": 30,  "pattern": r"파손|터짐|쏟아",                                "major": "배송", "minor": "파손·쏟아짐"},
    {"priority": 40,  "pattern": r"수거",                                         "major": "배송", "minor": "수거 문제"},
    {"priority": 50,  "pattern": r"이물",                                         "major": "품질", "minor": "이물"},
    {"priority": 60,  "pattern": r"변질",                                         "major": "품질", "minor": "변질"},
    {"priority": 70,  "pattern": r"식감|덜\s*익",                                  "major": "품질", "minor": "조리·식감"},
    {"priority": 80,  "pattern": r"누락|^소스$",                                   "major": "구성", "minor": "구성 누락"},
    {"priority": 90,  "pattern": r"오주문|주문\s*실수|오수정|타회사|소통\s*미스",     "major": "운영", "minor": "주문 오류"},
    {"priority": 100, "pattern": r"차감|혜택",                                     "major": "운영", "minor": "혜택·차감"},
    {"priority": 110, "pattern": r"취소",                                         "major": "운영", "minor": "취소"},
)


def compile_rules(rows) -> list[tuple[re.Pattern, str, str]]:
    out = []
    for r in sorted(rows, key=lambda x: int(x["priority"])):
        if not r.get("active", True):
            continue
        try:
            out.append((re.compile(r["pattern"]), r["major"], r["minor"]))
        except re.error:
            continue          # 잘못된 규칙은 건너뜀 (집계를 막지 않음)
    return out


def classify(memo: str | None, compiled) -> tuple[str, str]:
    m = (memo or "").strip()
    if not m:
        return UNCLASSIFIED
    for pat, major, minor in compiled:
        if pat.search(m):
            return major, minor
    return UNCLASSIFIED


_COMP = (("할인", "할인"), ("보상", "식사보상"), ("전액환불", "전액환불"), ("반품", "반품"), ("차감", "차감"))
_INCIDENT = re.compile(r"^\s*(\d{1,2}/\d{1,2}|\d{1,2}일)")


def comp_tags(memo: str | None) -> list[str]:
    """보상 방식 (사유와 별도 표시)."""
    m = memo or ""
    return [label for kw, label in _COMP if kw in m]


def incident_key(memo: str | None) -> str | None:
    """'16일변질의심…' → '16일', '10/30 변질건…' → '10/30' (같은 사고 묶음). 없으면 None."""
    hit = _INCIDENT.match(memo or "")
    return hit.group(1) if hit else None


def summarize_refunds(rows, compiled) -> dict[str, dict]:
    """분류별 합계 {minor: {major, n, qty, amount_vat, amount_ex}}."""
    out: dict[str, dict] = {}
    for r in rows:
        major, minor = classify(r.get("memo"), compiled)
        b = out.setdefault(minor, {"major": major, "n": 0, "qty": 0, "amount_vat": 0, "amount_ex": 0})
        b["n"] += 1
        b["qty"] += int(r.get("qty") or 0)
        b["amount_vat"] += int(r.get("amount_vat") or 0)
        b["amount_ex"] += int(r.get("amount_ex") or 0)
    return out


# ---------------------------------------------------------------- 행 펼치기
STOP_NUM = ("meals", "lunch_meals", "dinner_meals", "refund_qty",
            "gross_revenue", "refund_amount", "net_revenue", "internal_net", "cancel_loss")


def stop_rows(agg: dict, addr_meta: dict[int, dict]) -> list[dict]:
    """agg['stops'] → fact_stop_day 행. 고객사·권역은 addresses(account_id, street_address)에서."""
    out = []
    for s in agg.get("stops") or []:
        aid = s.get("address_id")
        meta = (addr_meta.get(int(aid)) if aid is not None else None) or {}
        sido, gu = region_of(meta.get("street_address"))
        row = {
            "stop_key": str(s["delivery_id"]),
            "meal": s.get("meal") or "lunch",
            "manager_id": s.get("manager_id"),
            "manager_name": s.get("manager_name"),
            "address_id": int(aid) if aid is not None else None,
            "account_id": meta.get("account_id"),
            "address_name": s.get("address_name"),
            "sido": sido,
            "gu": gu,
            "lat": s.get("latitude"),
            "lng": s.get("longitude"),
            "is_internal": bool(s.get("is_internal")),
            "cancelled": bool(s.get("cancelled")),
            "delivered": s.get("delivered_at") is not None,
            "lineups": s.get("lineups") or {},
        }
        row.update({k: int(s.get(k) or 0) for k in STOP_NUM})
        out.append(row)
    return out


def refund_rows(raw, targets: dict) -> list[dict]:
    """환불 원본 행 → fact_refund 행. 직원식 = 직원식 대상 주소·고객사 (build_day와 같은 설정)."""
    addr = set(targets.get("address_ids") or ())
    acc = set(targets.get("account_ids") or ())
    out = []
    for r in raw:
        amt = int(r.get("amount") or 0)
        aid, cid = r.get("address_id"), r.get("account_id")
        out.append({
            "detail_id": int(r["detail_id"]),
            "order_id": int(r["order_id"]),
            "account_id": cid,
            "address_id": aid,
            "delivery_id": None if r.get("delivery_id") is None else str(r["delivery_id"]),
            "source": r.get("source") or "web",
            "product_id": int(r["product_id"]),
            "qty": int(r.get("qty") or 0),
            "amount_vat": amt,
            "amount_ex": ex_vat(amt),
            "memo": (r.get("memo") or "").strip(),
            "is_internal": aid in addr or cid in acc,
            "created_raw": r.get("created_at"),
        })
    return out


def refund_diff(rows, totals: dict) -> int:
    """환불 행 합(직원식 제외, 부가세 제외) − build_day 환불(정상 + 배송 취소분).
    0이 정상. 묶음별 반올림·배송지 미연결 주문 때문에 작은 차이는 생길 수 있다."""
    mine = sum(r["amount_ex"] for r in rows if not r["is_internal"])
    base = int(totals.get("refund_amount") or 0) + int(totals.get("cancel_refund") or 0)
    return mine - base


def diff_ok(diff: int, n_rows: int) -> bool:
    """행마다 반올림 ±1원까지는 정상으로 본다."""
    return abs(diff) <= max(n_rows, 1)


def needs_save(d: date, row: dict | None, today: date, version: str, refresh_days: int) -> bool:
    """저장 안 됨 / 집계 버전 바뀜 / 최근 refresh_days일인데 오늘 아직 다시 저장 안 함 → 저장."""
    if row is None or row.get("cache_version") != version:
        return True
    saved = row.get("saved_at")
    if saved is None:
        return True
    saved_day = (saved.astimezone(KST) if saved.tzinfo else saved).date()
    return d >= today - timedelta(days=refresh_days) and saved_day < today
