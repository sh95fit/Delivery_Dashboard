"""S2-P4c-1 인센티브 계산 순수 함수 (DB 없음 → 단위 테스트 대상).

구간표 = [{"start": 300, "end": 370, "amount": 50}, ...]  amount = 1개(1곳)당 원
- 구간은 start 초과 ~ end 이하. 마지막 구간만 end 비움(None) 가능 = start 초과 전부
- 초과 기준 = 단가가 0보다 큰 첫 구간의 start (현재 제품 300, 고객사 40)
- 인센티브 = (수량 − 초과 기준) × 수량이 들어간 구간의 단가
- 마지막 구간에 끝값이 있는데 수량이 넘으면 → 마지막 구간 단가 적용 + 경고
- 제품 수 = 자동(가정식+프레시밀+라이트밀) − 제외 배송지 + 조정 목록 합 (S2-P4c-1c)
  조정은 라인업별(product_id) 또는 제품 총량(product_id=None). 금액 계산은 합계만 사용
- 미지급은 데일리 인센티브만 0원. 특수 수당(extras)은 별도로 더함
"""
from __future__ import annotations

MAX_BANDS = 20
KIND_LABEL = {"product": "제품 수", "account": "고객사 수"}
OVER_MAX_MSG = "해당 구간에 지정된 단가가 없어 최대 구간 단가를 적용합니다"
# 조정 가능한 라인업 = 집계 대상만. product_id → (배송지 수량 키, 표시명)
ADJ_LINEUPS = {4: ("gajung_qty", "가정식"), 23: ("fresh_qty", "프레시밀"), 29: ("light_qty", "라이트밀")}
# [D1] 파일럿 가정식 — 2026-12-01부터 제품 수 합산 (meal_rules.INC_V2_FROM). 이전은 표시만
PILOT_LINEUP = {21: ("pilot_qty", "파일럿 가정식")}
# [D1] 라인업 수량에 이미 포함된 혼합 배송 석식 상품 수량 키
MIX_KEYS = {4: "mix_gajung_qty", 23: "mix_fresh_qty", 29: "mix_light_qty"}


def lineups_for(include_pilot: bool) -> dict:
    return {**ADJ_LINEUPS, **PILOT_LINEUP} if include_pilot else dict(ADJ_LINEUPS)


def check_bands(kind: str, bands: list[dict]) -> list[dict]:
    """구간표 검사 → 시작값 순으로 정리해 돌려줌. 저장을 막는 사유는 ValueError (메시지 그대로 화면 표시)."""
    label = KIND_LABEL.get(kind, kind)
    if not bands:
        raise ValueError(f"{label} 구간을 1개 이상 입력하세요")
    if len(bands) > MAX_BANDS:
        raise ValueError(f"{label} 구간은 {MAX_BANDS}개까지 입력할 수 있습니다")
    rows = sorted(
        ({"start": int(b["start"]), "end": None if b.get("end") is None else int(b["end"]),
          "amount": int(b["amount"])} for b in bands),
        key=lambda b: b["start"],
    )
    if rows[0]["start"] != 0:
        raise ValueError(f"{label} 첫 구간은 0부터 시작해야 합니다 (지금 {rows[0]['start']})")
    for i, b in enumerate(rows):
        last = i == len(rows) - 1
        if b["amount"] < 0:
            raise ValueError(f"{label} 단가는 0원 이상이어야 합니다")
        if b["end"] is None:
            if not last:
                raise ValueError(f"{label} 끝값 비움(이상 전부)은 마지막 구간에만 쓸 수 있습니다 "
                                 f"({b['start']} 초과 구간)")
            continue
        if b["end"] <= b["start"]:
            raise ValueError(f"{label} {b['start']}~{b['end']} 구간은 끝값이 시작값보다 커야 합니다")
        if not last and rows[i + 1]["start"] != b["end"]:
            raise ValueError(f"{label} 구간이 끊기거나 겹칩니다 — {b['start']}~{b['end']} 다음 구간은 "
                             f"{b['end']}부터 시작해야 합니다 (지금 {rows[i + 1]['start']})")
    if all(b["amount"] == 0 for b in rows):
        raise ValueError(f"{label} 단가가 있는 구간이 없습니다")
    return rows


def threshold(bands: list[dict]) -> int:
    """초과 기준 = 단가가 있는 첫 구간의 시작값"""
    return next(b["start"] for b in bands if b["amount"] > 0)


def band_pay(q: int, bands: list[dict]) -> dict:
    """수량 q → {amount, excess(초과분), unit(적용 단가), over_max(마지막 구간 끝값 초과)}"""
    th = threshold(bands)
    if q <= th:
        return {"amount": 0, "excess": 0, "unit": 0, "over_max": False}
    for b in bands:
        if b["start"] < q and (b["end"] is None or q <= b["end"]):
            return {"amount": (q - th) * b["amount"], "excess": q - th, "unit": b["amount"], "over_max": False}
    last = bands[-1]
    return {"amount": (q - th) * last["amount"], "excess": q - th, "unit": last["amount"], "over_max": True}


def _lineup_qty(s: dict, lineups: dict) -> dict[int, int]:
    """배송지 한 곳의 라인업별 수량. 프레시·라이트 구분이 없으면(이전 형식) mil_qty를 프레시 칸에 둔다."""
    out = {pid: int(s.get(key) or 0) for pid, (key, _) in lineups.items()}
    if s.get("fresh_qty") is None and s.get("light_qty") is None:
        out[23] = int(s.get("mil_qty") or 0)
    return out


def day_row(stops: list[dict], excluded: dict, adjs: list[dict], accounts: int | None,
            rate: dict | None, held: bool, extras_total: int,
            shared: set | frozenset = frozenset(), *, include_pilot: bool = False) -> dict:
    """계정 하루 계산.
    stops: [{"address_id", "gajung_qty", "fresh_qty", "light_qty", "pilot_qty", "dinner_qty",
             "mix_gajung_qty", "mix_fresh_qty", "mix_light_qty"}]
           mix_* = 라인업 수량에 이미 포함된 혼합 배송 고객사의 석식 상품 (D1)
    excluded: {address_id: 제외 기록}   adjs: [{"product_id": 4|23|29|21|None, "qty": ±n}] (None = 제품 총량)
    accounts: 입력한 고객사 수(None = 미입력)   rate: {"product": 구간, "account": 구간} 또는 None
    shared: 그날 '제외하지 않은' 계정 2곳 이상에 배정된 배송지 id
    include_pilot: [D1] True(2026-12-01~) = 파일럿 가정식 합산. False = 표시만 (이전 금액 보존)"""
    lu = lineups_for(include_pilot)
    auto_by = {pid: 0 for pid in lu}
    excl_by = {pid: 0 for pid in lu}
    mix_by = {pid: 0 for pid in MIX_KEYS}
    mixed_auto_by = {pid: 0 for pid in lu}   # [D1-c] 혼합 배송 배송지 라인업 수량 (제외 전, 가정식·밀 칸 기준)
    mixed_left = 0                           # [D1-c] 혼합 배송 배송지 수량 합 (제외 후, 금액 기준)    
    dinner = pilot = 0
    here: set[int] = set()
    shared_left = False
    for s in stops:
        aid = int(s["address_id"])
        here.add(aid)
        is_mixed = bool(int(s.get("mixed") or 0))
        for pid, v in _lineup_qty(s, lu).items():
            auto_by[pid] += v
            if aid in excluded:
                excl_by[pid] += v
            if is_mixed:
                mixed_auto_by[pid] += v
                if aid not in excluded:
                    mixed_left += v
        if aid not in excluded:
            for pid, key in MIX_KEYS.items():
                mix_by[pid] += int(s.get(key) or 0)
        dinner += int(s.get("dinner_qty") or 0)
        pilot += int(s.get("pilot_qty") or 0)
        if aid not in excluded and aid in shared:
            shared_left = True

    warns: list[str] = []
    adj_by = {pid: 0 for pid in lu}
    adj_total = 0
    for a in adjs or []:
        pid, v = a.get("product_id"), int(a.get("qty") or 0)
        if pid is None:
            adj_total += v
        elif int(pid) in adj_by:
            adj_by[int(pid)] += v
        else:
            adj_total += v
            warns.append(f"조정 대상이 아닌 상품({pid}) 조정은 제품 총량으로 계산했습니다")

    orphan = len(set(excluded) - here)
    if orphan:
        warns.append(f"제외한 배송지 {orphan}곳이 이 계정 배정에 없습니다 (배정이 바뀌었는지 확인)")
    if shared_left:
        warns.append("다른 계정과 함께 배정된 배송지가 있습니다 — 실제로 처리하지 않은 계정에서 배송지를 제외하세요")

    lineups = []
    for pid, (_, label) in lu.items():
        final = auto_by[pid] - excl_by[pid] + adj_by[pid]
        lineups.append({"product_id": pid, "label": label, "auto": auto_by[pid],
                        "excluded": excl_by[pid], "adjust": adj_by[pid], "final": final})
        if final < 0:
            warns.append(f"{label} 조정 후 수량이 {final}입니다 — 조정 목록을 확인하세요")

    auto = sum(auto_by.values())
    excl = sum(excl_by.values())
    delta = adj_total + sum(adj_by.values())
    raw = auto - excl + delta
    product_total = max(0, raw)
    if raw < 0:
        warns.append("조정 후 제품 수가 0보다 작아 0으로 계산했습니다")
    mix_qty = sum(mix_by.values())          # 혼합 배송 배송지 중 석식 상품 (제외 후)
    nomix_total = max(0, raw - mixed_left)  # [D1-c] 혼합 배송 배송지를 뺀 제품 수 (보기 전용, 조정 목록은 여기에 남김)

    need_accounts = accounts is None and bool(stops)      # 배송이 없는 날(특수 수당만)은 입력 불필요
    has_rate = bool(rate and rate.get("product") and rate.get("account"))
    prod = acc = None
    nomix_prod = None
    if has_rate:
        prod = band_pay(product_total, rate["product"])
        nomix_prod = band_pay(nomix_total, rate["product"])["amount"]
        if prod["over_max"]:
            warns.append(f"제품 수 {product_total} — {OVER_MAX_MSG} ({prod['unit']:,}원)")
        if not need_accounts:
            q = 0 if accounts is None else int(accounts)
            acc = band_pay(q, rate["account"])
            if acc["over_max"]:
                warns.append(f"고객사 수 {q} — {OVER_MAX_MSG} ({acc['unit']:,}원)")
    else:
        warns.append("적용할 단가표가 없습니다 (인센티브 > 단가표에서 적용 시작일 확인)")

    incentive = prod["amount"] + acc["amount"] if prod is not None and acc is not None else None
    if held:
        status, payable = "held", 0
    elif not has_rate:
        status, payable = "no_rate", None
    elif need_accounts:
        status, payable = "need_accounts", None
    else:
        status, payable = "ok", incentive
    extras_total = int(extras_total or 0)
    return {
        "stops": len(stops),
        "gajung_qty": auto_by[4], "fresh_qty": auto_by[23], "light_qty": auto_by[29],
        "mil_qty": auto_by[23] + auto_by[29],
        "dinner_qty": dinner, "pilot_qty": pilot,
        "auto_qty": auto, "excluded_qty": excl, "adj_total": adj_total, "delta": delta,
        "lineups": lineups, "product_total": product_total, "accounts": accounts,
        "product_incentive": prod["amount"] if prod else None, "product_unit": prod["unit"] if prod else None,
        "account_incentive": acc["amount"] if acc else None, "account_unit": acc["unit"] if acc else None,
        "incentive": incentive, "held": held, "payable": payable,
        "extras": extras_total, "total": (payable or 0) + extras_total,
        "status": status, "warns": warns,
        # [D1] 파일럿 합산 여부 · 혼합 석식 상품 (보기 필터용 — 지급 금액은 위 값)
        "pilot_in_total": include_pilot,
        "mix_qty": mix_qty,
        "mixed_qty": mixed_left,
        "mixed_lineups": [{"product_id": pid, "qty": q} for pid, q in mixed_auto_by.items()],
        "nomix_total": nomix_total,
        "nomix_product_incentive": nomix_prod,
        "mixed_product_incentive": None if prod is None else prod["amount"] - nomix_prod,
    }


def assign_owner(mid: int, logged: list[int], fixed: list[int],
                 day_acc: dict[int, int | None], off: set[int],
                 chosen: int | None = None, taken: set[int] | frozenset = frozenset()
                 ) -> tuple[int | None, str | None, str | None]:
    """S2-P4c-2b 계정(mid)의 그날 인센티브를 받을 인력 → (worker_id, 근거, 못 찾은 사유).
    근거 = chosen(담당 지정) / log(근무 기록 그날 계정) / fixed(고정 계정)
    chosen  = 그날 이 계정 담당으로 지정된 인력 (정규직 포함, 최우선)
    logged  = 그날 근무 기록의 '그날 계정'이 mid 인 인력 (시급제)
    fixed   = 그날 mid 를 고정 계정으로 가진 인력
    day_acc = 그날 근무 기록이 있는 인력 → 그날 계정 (None = 고정 계정으로 근무)
    off     = 그날 휴무 인력
    taken   = 그날 다른 계정 담당으로 지정된 인력 (고정 계정 후보에서 뺌)"""
    if chosen is not None:
        return chosen, "chosen", None
    if len(logged) == 1:
        return logged[0], "log", None
    if len(logged) > 1:
        return None, None, "같은 날 이 계정으로 근무 기록된 인력이 여러 명입니다 — 일자별 입력에서 담당 지정"
    cands = [w for w in fixed if w not in off and w not in taken and day_acc.get(w, mid) in (None, mid)]
    if len(cands) == 1:
        return cands[0], "fixed", None
    if cands:
        return None, None, "이 계정의 고정 보유자가 여러 명입니다 — 일자별 입력에서 담당 지정"
    return None, None, "담당 인력을 찾지 못했습니다 — 일자별 입력에서 담당 지정 (또는 근무 기록 그날 계정·고정 계정 확인)"

