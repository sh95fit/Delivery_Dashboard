"""P7-0 매출 분석 스냅샷 — 순수 함수 (DB 없음 → 단위 테스트 대상).

숫자는 새로 계산하지 않는다. build_day() 결과(agg)와 환불 원본 행을 표 행으로 펼치기만 한다.
- 금액 = order-details.total_amount, 부가세 제외는 day_aggregate.ex_vat (build_day와 같은 함수)
- 환불 사유 = 환불 행(is_refund=1) memo만. 판매 행 memo는 다른 용도
- [P7-0b] 사유 분류 = 카테고리 - 키워드(포함/일치/제외). 건별 지정 > 메모 묶음 지정 > 자동
  자동: 맞는 카테고리 0개 = 미분류, 2개 이상 = 복수사유. 긴 키워드가 겹친 짧은 키워드를 덮음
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


# ---------------------------------------------------------------- 환불 사유 (카테고리 - 키워드)
UNCLASSIFIED = ("미분류", "미분류")
MULTI = ("복수", "복수사유")

# (대분류, 카테고리, 순서, 포함, 일치, 제외) — migrations/048 기본값과 같아야 함 (테스트로 확인)
DEFAULT_TAXONOMY: tuple[tuple, ...] = (
    ("배송", "배송지연", 10, ("지연", "늦게도착"), (), ()),
    ("배송", "배송 누락", 20, ("배송누락", "전구성누락", "미배송"), (), ()),
    ("배송", "파손·쏟아짐", 30, ("파손", "터짐", "쏟아", "깨짐"), (), ()),
    ("배송", "수거 문제", 40, ("수거",), (), ()),
    ("품질", "이물질", 50, ("이물", "머리카락", "벌레"), (), ()),
    ("품질", "변질", 60, ("변질", "상함", "곰팡", "쉼"), (), ()),
    ("품질", "조리·식감", 70, ("식감", "덜익", "설익"), (), ()),
    ("구성", "구성 누락", 80, ("누락", "빠짐", "미포함"), ("소스",), ()),
    ("운영", "주문 오류", 90, ("오주문", "주문실수", "오수정", "타회사", "소통미스", "중복주문"), (), ()),
    ("운영", "혜택·차감", 100, ("차감", "혜택"), (), ()),
    ("운영", "취소", 110, ("취소",), (), ("지연",)),
)

_NORM = re.compile(r"[^0-9a-z가-힣]")


def norm(s: str | None) -> str:
    """비교용 메모: 소문자 + 한글·영문·숫자만 ('배송 지연(취소)' → '배송지연취소')."""
    return _NORM.sub("", (s or "").lower())


def default_taxonomy_rows() -> tuple[list[dict], list[dict]]:
    """DEFAULT_TAXONOMY → (categories, keywords) 행 (테스트·참고용, id = 1부터)."""
    cats, kws = [], []
    for i, (major, name, sort, contains, exact, exclude) in enumerate(DEFAULT_TAXONOMY, start=1):
        cats.append({"id": i, "major": major, "name": name, "sort": sort, "active": True})
        for kind, words in (("contains", contains), ("exact", exact), ("exclude", exclude)):
            kws += [{"category_id": i, "keyword": w, "kind": kind} for w in words]
    return cats, kws


def build_taxonomy(categories, keywords) -> list[dict]:
    """DB 행 → 분류기 입력. 비활성 카테고리·빈 키워드는 뺀다. 순서 = sort, id."""
    by: dict[int, dict] = {}
    for c in sorted(categories, key=lambda c: (int(c.get("sort") or 0), int(c["id"]))):
        if not c.get("active", True):
            continue
        by[int(c["id"])] = {"id": int(c["id"]), "major": c["major"], "name": c["name"],
                            "contains": [], "exact": set(), "exclude": []}
    for k in keywords:
        c = by.get(int(k["category_id"]))
        kw = norm(k.get("keyword"))
        if c is None or not kw:
            continue
        kind = k.get("kind") or "contains"
        if kind == "exact":
            c["exact"].add(kw)
        elif kind == "exclude":
            c["exclude"].append(kw)
        else:
            c["contains"].append(kw)
    return list(by.values())


def _hit(c: dict, kind: str, keywords) -> dict:
    return {"kind": kind, "category_id": c["id"], "major": c["major"], "name": c["name"],
            "candidates": [c["name"]], "keywords": list(keywords)}


def _special(label: tuple[str, str], candidates=(), keywords=()) -> dict:
    return {"kind": "multi" if label == MULTI else "none", "category_id": None,
            "major": label[0], "name": label[1], "candidates": list(candidates), "keywords": list(keywords)}


def auto_classify(memo: str | None, tax: list[dict]) -> dict:
    """키워드 자동 분류. kind = auto(1개) | multi(복수사유) | none(미분류)."""
    m = norm(memo)
    if not m:
        return _special(UNCLASSIFIED)
    exact = [c for c in tax if m in c["exact"]]
    if len(exact) == 1:
        return _hit(exact[0], "auto", [m])
    if len(exact) > 1:
        return _special(MULTI, [c["name"] for c in exact], [m])

    hits = []                                   # (category_id, 시작, 끝, 키워드)
    for c in tax:
        for kw in c["contains"]:
            i = m.find(kw)
            while i >= 0:
                hits.append((c["id"], i, i + len(kw), kw))
                i = m.find(kw, i + 1)
    # 다른 카테고리의 더 긴 키워드 안에 들어간 짧은 키워드는 버림 ('전구성누락' ⊃ '누락')
    keep = [h for h in hits if not any(
        o[0] != h[0] and o[1] <= h[1] and h[2] <= o[2] and o[2] - o[1] > h[2] - h[1] for o in hits)]
    found: dict[int, list[str]] = {}
    for cid, _s, _e, kw in keep:
        lst = found.setdefault(cid, [])
        if kw not in lst:
            lst.append(kw)
    cats = [c for c in tax if c["id"] in found and not any(x in m for x in c["exclude"])]
    if not cats:
        return _special(UNCLASSIFIED)
    if len(cats) == 1:
        return _hit(cats[0], "auto", found[cats[0]["id"]])
    return _special(MULTI, [c["name"] for c in cats], [kw for c in cats for kw in found[c["id"]]])


def resolve(detail_id: int, memo: str | None, tax: list[dict],
            memo_over: dict[str, int], row_over: dict[int, int]) -> dict:
    """건별 지정 > 메모 묶음 지정 > 자동. 지정 카테고리가 비활성이면 자동으로."""
    cats = {c["id"]: c for c in tax}
    for kind, cid in (("row", row_over.get(int(detail_id))), ("memo", memo_over.get(norm(memo)))):
        if cid in cats:
            return _hit(cats[cid], kind, [])
    return auto_classify(memo, tax)


def summarize(rows) -> dict[str, dict]:
    """분류된 환불 행 → 카테고리별 합계 {name: {major, n, qty, amount_vat, amount_ex, manual}}."""
    out: dict[str, dict] = {}
    for r in rows:
        b = out.setdefault(r["category"], {"major": r["major"], "n": 0, "qty": 0,
                                           "amount_vat": 0, "amount_ex": 0, "manual": 0})
        b["n"] += 1
        b["qty"] += int(r.get("qty") or 0)
        b["amount_vat"] += int(r.get("amount_vat") or 0)
        b["amount_ex"] += int(r.get("amount_ex") or 0)
        if r["kind"] in ("row", "memo"):
            b["manual"] += 1
    return out


def memo_groups(rows) -> list[dict]:
    """같은 메모(norm) 묶음 — 관리 화면용. 미분류 → 복수사유 → 나머지, 건수 많은 순."""
    g: dict[str, dict] = {}
    for r in rows:
        key = norm(r.get("memo"))
        b = g.get(key)
        if b is None:
            b = g[key] = {"memo_norm": key, "examples": [], "n": 0, "qty": 0, "amount_vat": 0,
                          "row_override": 0, "category": None, "major": None, "kind": None, "candidates": [], "keywords": []}
        raw = (r.get("memo") or "").strip()
        if raw and raw not in b["examples"] and len(b["examples"]) < 3:
            b["examples"].append(raw)
        b["n"] += 1
        b["qty"] += int(r.get("qty") or 0)
        b["amount_vat"] += int(r.get("amount_vat") or 0)
        if r["kind"] == "row":
            b["row_override"] += 1
        elif b["kind"] is None:
            b.update(category=r["category"], major=r["major"], kind=r["kind"], candidates=r["candidates"],
                         keywords=r.get("keywords") or [])
    order = {"none": 0, "multi": 1}
    return sorted(g.values(), key=lambda b: (order.get(b["kind"], 2), -b["n"]))


def daily_cells(rows) -> list[dict]:
    """[P7-1e] 집계 카드·차트용 — (배송일, 메모 묶음, 분류)별 합계. 화면이 필터·대분류/카테고리·일/주/월로 다시 묶는다."""
    g: dict[tuple, dict] = {}
    for r in rows:
        d = r["work_date"]
        day = d.isoformat() if hasattr(d, "isoformat") else str(d)
        key = (day, norm(r.get("memo")), r["category"], r["major"], r["kind"])
        b = g.get(key)
        if b is None:
            b = g[key] = {"date": day, "memo_norm": key[1], "category": r["category"], "major": r["major"],
                          "kind": r["kind"], "n": 0, "qty": 0, "amount_vat": 0}
        b["n"] += 1
        b["qty"] += int(r.get("qty") or 0)
        b["amount_vat"] += int(r.get("amount_vat") or 0)
    return sorted(g.values(), key=lambda b: (b["date"], b["memo_norm"], b["category"]))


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
    if "lines_diff" in row and row["lines_diff"] is None:     # [P7-2c-0] 상품 행(fact_sale_line) 생기기 전 저장분
        return True
    saved = row.get("saved_at")
    if saved is None:
        return True
    saved_day = (saved.astimezone(KST) if saved.tzinfo else saved).date()
    return d >= today - timedelta(days=refresh_days) and saved_day < today


# ---------------------------------------------------------------- [P7-1a] 변경 미리보기
def apply_keyword_change(categories, keywords, add: dict | None = None, remove_id: int | None = None):
    """키워드 1개 추가/삭제를 반영한 사본 (DB·원본 목록은 그대로). 미리보기 전용."""
    kws = [k for k in keywords if remove_id is None or int(k.get("id") or 0) != int(remove_id)]
    if add:
        kws = kws + [{"category_id": int(add["category_id"]), "keyword": add["keyword"],
                      "kind": add.get("kind") or "contains"}]
    return list(categories), kws


def change_impact(rows, tax_before, tax_after, memo_over, row_over, limit: int = 50) -> dict:
    """규칙 변경 전후 분류가 달라지는 환불 행 → (메모, 전, 후) 묶음. 직접 지정된 행은 바뀌지 않음."""
    g: dict[tuple, dict] = {}
    for r in rows:
        a = resolve(r["detail_id"], r.get("memo"), tax_before, memo_over, row_over)
        b = resolve(r["detail_id"], r.get("memo"), tax_after, memo_over, row_over)
        if a["name"] == b["name"]:
            continue
        key = (norm(r.get("memo")), a["name"], b["name"])
        x = g.get(key)
        if x is None:
            x = g[key] = {"memo_norm": key[0], "example": (r.get("memo") or "").strip(),
                          "before": a["name"], "after": b["name"], "n": 0, "qty": 0, "amount_vat": 0}
        x["n"] += 1
        x["qty"] += int(r.get("qty") or 0)
        x["amount_vat"] += int(r.get("amount_vat") or 0)
    items = sorted(g.values(), key=lambda x: (-x["n"], -x["amount_vat"]))
    return {"changed": sum(x["n"] for x in items), "amount_vat": sum(x["amount_vat"] for x in items),
            "groups": items[:limit], "more": max(len(items) - limit, 0)}
