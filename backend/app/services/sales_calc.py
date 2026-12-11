"""[P7-1c] 매출 관리 집계 — 순수 함수 (DB 없음 → 단위 테스트 대상).

숫자는 새로 계산하지 않는다. fact_stop_day(배송 건) · fact_refund(환불 행)를 기간·기준별로 더하기만 한다.
- 식사 탭: 추이·요일·노선·권역·고객사 = 배송 건 식사(stop.meal), 라인업 = 상품 식사(meal_rules) [D2-c11·12]
- 주 = 월요일 시작 (PeriodPicker와 같음)
"""
from __future__ import annotations

from datetime import date, timedelta

from app.services import meal_rules

GRANS = ("day", "week", "month", "year")
DIMS = ("weekday", "lineup", "manager", "region", "account")
MEALS = ("all", "lunch", "dinner")
WEEKDAYS = ("월", "화", "수", "목", "금", "토", "일")
NUM = ("gross_revenue", "refund_amount", "net_revenue", "cancel_loss", "internal_net",
       "meals", "lunch_meals", "dinner_meals")
BASE = ("gross_revenue", "refund_amount", "net_revenue", "cancel_gross", "cancel_refund", "cancel_loss", "internal_net")
_GROUP_ORDER = list(meal_rules.LINEUP_LABELS)


def check(gran: str | None = None, dim: str | None = None, meal: str | None = None) -> None:
    if gran is not None and gran not in GRANS:
        raise ValueError("집계 단위는 일·주·월·연 중 하나입니다")
    if dim is not None and dim not in DIMS:
        raise ValueError("기준은 요일·라인업·노선·권역·고객사 중 하나입니다")
    if meal is not None and meal not in MEALS:
        raise ValueError("식사는 전체·중식·석식 중 하나입니다")


def as_date(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def days_of(frm: date, to: date) -> list[date]:
    return [frm + timedelta(days=i) for i in range((to - frm).days + 1)]


def bucket_of(d: date, gran: str) -> str:
    if gran == "day":
        return d.isoformat()
    if gran == "week":
        return (d - timedelta(days=d.weekday())).isoformat()
    if gran == "month":
        return f"{d.year:04d}-{d.month:02d}"
    if gran == "year":
        return f"{d.year:04d}"
    raise ValueError("집계 단위는 일·주·월·연 중 하나입니다")


def pick_meal(stops, meal: str | None) -> list[dict]:
    if meal in (None, "all"):
        return list(stops)
    dn = meal == "dinner"
    return [s for s in stops if (s.get("meal") == "dinner") == dn]


# ---------------------------------------------------------------- 합계 묶음
def _new() -> dict:
    b = {k: 0 for k in NUM}
    b.update(stops=0, cancel_stops=0, open_days=0, _acc=set(), _days=set(), _addr=set())  # [P7-2c-4] _addr
    b.update(internal_stops=0, internal_meals=0, unlinked_stops=0, unlinked_net=0)        # [P7-2c-5]
    return b


def _add(b: dict, s: dict) -> None:
    """[P7-2c-5] 배송 건·배송지·고객사 수 = 노선 미연결 제외 (따로 unlinked_stops · unlinked_net). 금액(NUM)은 모두 더함.
    직원식 배송 건은 수에 포함하고 따로 internal_stops · internal_meals."""
    for k in NUM:
        b[k] += int(s.get(k) or 0)
    if s.get("unlinked"):
        b["unlinked_stops"] += 1
        b["unlinked_net"] += int(s.get("net_revenue") or 0)
    else:
        b["stops"] += 1                # 배송 건수 (같은 배송지 여러 날 = 여러 건)
        if s.get("address_id") is not None:
            b["_addr"].add(s["address_id"])
        if s.get("account_id") is not None:
            b["_acc"].add(s["account_id"])
        if s.get("is_internal"):
            b["internal_stops"] += 1
            b["internal_meals"] += int(s.get("meals") or 0)
    if s.get("cancelled"):
        b["cancel_stops"] += 1
    b["_days"].add(as_date(s["work_date"]))


def _finish(b: dict) -> dict:
    out = {k: v for k, v in b.items() if not k.startswith("_")}
    out["accounts"] = len(b["_acc"])
    out["addresses"] = len(b.get("_addr") or ())      # [P7-2c-4] 중복 제외
    out["data_days"] = len(b["_days"])
    od, dd = out["open_days"], out["data_days"]
    out["avg_net"] = round(out["net_revenue"] / od) if od else None          # 영업일 평균
    out["avg_meals"] = round(out["meals"] / od, 1) if od else None
    out["net_per_day"] = round(out["net_revenue"] / dd) if dd else None      # 배송한 날 평균 (노선·고객사)
    return out


def totals(stops, frm: date, to: date, is_open) -> dict:
    b = _new()
    b["open_days"] = sum(1 for d in days_of(frm, to) if is_open(d))
    for s in stops:
        _add(b, s)
    return _finish(b)


def series(stops, frm: date, to: date, gran: str, is_open) -> list[dict]:
    """빈 구간도 0으로 채움 (차트 x축 고정). start/end = 그 구간 중 조회 범위 안 첫날·끝날."""
    acc: dict[str, dict] = {}
    for d in days_of(frm, to):
        k = bucket_of(d, gran)
        b = acc.get(k)
        if b is None:
            b = acc[k] = _new()
            b["start"] = d.isoformat()
        b["end"] = d.isoformat()
        if is_open(d):
            b["open_days"] += 1
    for s in stops:
        b = acc.get(bucket_of(as_date(s["work_date"]), gran))
        if b is not None:
            _add(b, s)
    return [{"key": k, **_finish(b)} for k, b in acc.items()]


def by_weekday(stops, frm: date, to: date, is_open) -> list[dict]:
    acc = {wd: _new() for wd in range(7)}
    for d in days_of(frm, to):
        if is_open(d):
            acc[d.weekday()]["open_days"] += 1
    for s in stops:
        _add(acc[as_date(s["work_date"]).weekday()], s)
    return [{"key": str(wd), "label": WEEKDAYS[wd], **_finish(b)}
            for wd, b in acc.items() if b["open_days"] or b["stops"] or b["unlinked_stops"]]


def region_label(s: dict) -> str:
    sido, gu = s.get("sido"), s.get("gu")
    if sido and gu:
        return f"{sido} {gu}"
    if sido:
        return f"{sido} (구 미확인)"
    return "주소 미확인"


def _key(s: dict, dim: str) -> tuple[str, str | None]:
    if dim == "manager":
        if s.get("unlinked"):
            return "unlinked", "노선 미연결"
        mid = s.get("manager_id")
        return ("none", "미배정") if mid is None else (str(mid), s.get("manager_name") or f"매니저 {mid}")
    if dim == "region":
        lb = region_label(s)
        return lb, lb
    if dim == "account":
        aid = s.get("account_id")
        return ("none", "고객사 미확인") if aid is None else (str(aid), None)   # 이름은 서비스에서 채움
    raise ValueError("기준은 노선·권역·고객사 중 하나입니다")


def by_key(stops, dim: str) -> list[dict]:
    acc: dict[str, dict] = {}
    labels: dict[str, str] = {}
    for s in stops:
        k, lb = _key(s, dim)
        b = acc.get(k)
        if b is None:
            b = acc[k] = _new()
        if lb:
            labels[k] = lb
        _add(b, s)
    return [{"key": k, "label": labels.get(k), **_finish(b)} for k, b in acc.items()]


def by_lineup(stops, meal: str | None = "all") -> list[dict]:
    """상품 기준 [D2-c12]. 전체 = 라인업 묶음(구·신 ID, 중식·석식 합산), 중식/석식 = 상품 한 줄씩.
    배송 건 식사와 무관 (혼합 배송의 석식 상품은 석식으로). qty는 직원식 포함, net_revenue는 직원식·취소 제외."""
    whole = meal in (None, "all")
    acc: dict[str, dict] = {}
    for s in stops:
        for pid, v in (s.get("lineups") or {}).items():
            p = meal_rules.PRODUCTS.get(int(pid)) if str(pid).isdigit() else None
            if p is None:
                continue
            group, pmeal, name = p
            if not whole and pmeal != meal:
                continue
            key = group if whole else str(pid)
            b = acc.get(key)
            if b is None:
                b = acc[key] = {"key": key, "label": meal_rules.LINEUP_LABELS.get(group, name) if whole else name,
                                "group": group, "_meals": set(), "qty": 0, "internal_qty": 0,
                                "net_revenue": 0, "_days": set()}
            b["_meals"].add(pmeal)
            b["qty"] += int(v.get("qty") or 0)
            b["internal_qty"] += int(v.get("internal_qty") or 0)
            b["net_revenue"] += int(v.get("amount") or 0)
            b["_days"].add(as_date(s["work_date"]))
    rows = []
    for b in acc.values():
        ms, days = b.pop("_meals"), b.pop("_days")
        b["meal"] = "mix" if len(ms) > 1 else next(iter(ms))
        b["data_days"] = len(days)
        rows.append(b)
    return sorted(rows, key=lambda r: (_GROUP_ORDER.index(r["group"]) if r["group"] in _GROUP_ORDER else 99, r["key"]))


def with_share(rows: list[dict], sort: bool = True) -> list[dict]:
    total = sum(int(r.get("net_revenue") or 0) for r in rows)
    for r in rows:
        r["share"] = round(int(r.get("net_revenue") or 0) / total, 4) if total else 0.0
    return sorted(rows, key=lambda r: -int(r.get("net_revenue") or 0)) if sort else rows


def _cmp(r: dict, p: dict | None) -> None:
    c = int((p or {}).get("net_revenue") or 0)
    r["cmp_net_revenue"] = c
    r["delta"] = int(r.get("net_revenue") or 0) - c
    r["delta_rate"] = round(r["delta"] / c, 4) if c else None
    if p is not None and "avg_net" in p:
        r["cmp_avg_net"] = p["avg_net"]


def with_compare(rows: list[dict], prev: list[dict]) -> list[dict]:
    """비교 기간 값·증감. 비교 기간에만 있던 행(빠진 고객사 등)은 only_prev로 뒤에 붙임."""
    pm = {r["key"]: r for r in prev}
    seen = set()
    for r in rows:
        seen.add(r["key"])
        _cmp(r, pm.get(r["key"]))
    for k, p in pm.items():
        if k in seen:
            continue
        r = {"key": k, "label": p.get("label"), "net_revenue": 0, "gross_revenue": 0, "refund_amount": 0,
             "meals": 0, "stops": 0, "qty": 0, "share": 0.0, "only_prev": True}
        _cmp(r, p)
        rows.append(r)
    return rows


def day_base(totals_list) -> dict:
    """하루 집계(build_day totals) 합 — 환불 분석의 기준 금액 (부가세 제외)."""
    return {k: sum(int((t or {}).get(k) or 0) for t in totals_list) for k in BASE}


# ---------------------------------------------------------------- 환불 분석
def _product(pid) -> tuple[str | None, str | None]:
    p = meal_rules.PRODUCTS.get(int(pid)) if pid is not None else None
    return (p[2], p[1]) if p else (None if pid is None else str(pid), None)


def _ref_new(**kw) -> dict:
    return {**kw, "n": 0, "qty": 0, "amount_vat": 0, "amount_ex": 0}


def _ref_add(b: dict, qty: int, vat: int, ex: int) -> None:
    b["n"] += 1
    b["qty"] += qty
    b["amount_vat"] += vat
    b["amount_ex"] += ex


def _pareto(rows: list[dict], total: int) -> list[dict]:
    rows = sorted(rows, key=lambda r: -r["amount_ex"])
    cum = 0
    for r in rows:
        cum += r["amount_ex"]
        r["share"] = round(r["amount_ex"] / total, 4) if total else 0.0
        r["cum_share"] = round(cum / total, 4) if total else 0.0
    return rows


def refund_report(rows, stops, frm: date, to: date, gran: str) -> dict:
    """분류된 환불 행 → 카테고리·대분류(파레토), 기간별 추이, 보상 방식, 사고 묶음, 상세.
    매니저·식사·배송지 이름 = 배송 건(delivery_id, 없으면 같은 날·같은 주소)에서."""
    by_stop = {str(s["stop_key"]): s for s in stops if s.get("stop_key") is not None}
    by_addr: dict = {}
    for s in stops:
        if s.get("address_id") is not None:
            by_addr.setdefault((as_date(s["work_date"]), int(s["address_id"])), s)
    keys = list(dict.fromkeys(bucket_of(d, gran) for d in days_of(frm, to)))
    total = _ref_new()
    cats: dict = {}
    majors: dict = {}
    comps: dict = {}
    incidents: dict = {}
    trend: dict = {}
    items = []
    for r in rows:
        d = as_date(r["work_date"])
        qty, vat, ex = int(r.get("qty") or 0), int(r.get("amount_vat") or 0), int(r.get("amount_ex") or 0)
        _ref_add(total, qty, vat, ex)
        cat = cats.setdefault(r["category"], _ref_new(category=r["category"], major=r["major"], manual=0))
        _ref_add(cat, qty, vat, ex)
        if r.get("kind") in ("row", "memo"):
            cat["manual"] += 1
        _ref_add(majors.setdefault(r["major"], _ref_new(major=r["major"])), qty, vat, ex)
        t = trend.setdefault(r["category"], dict.fromkeys(keys, 0))
        k = bucket_of(d, gran)
        if k in t:
            t[k] += ex
        for tag in r.get("comp") or []:
            _ref_add(comps.setdefault(tag, _ref_new(comp=tag)), qty, vat, ex)
        if r.get("incident"):
            inc = incidents.setdefault(r["incident"], _ref_new(incident=r["incident"], categories=[]))
            _ref_add(inc, qty, vat, ex)
            if r["category"] not in inc["categories"]:
                inc["categories"].append(r["category"])
        s = by_stop.get(str(r["delivery_id"])) if r.get("delivery_id") else None
        if s is None and r.get("address_id") is not None:
            s = by_addr.get((d, int(r["address_id"])))
        label, pmeal = _product(r.get("product_id"))
        items.append({
            "work_date": d.isoformat(), "detail_id": r.get("detail_id"), "order_id": r.get("order_id"),
            "account_id": r.get("account_id"), "address_id": r.get("address_id"),
            "address_name": (s or {}).get("address_name"), "manager_name": (s or {}).get("manager_name"),
            "meal": (s or {}).get("meal"), "product_id": r.get("product_id"), "product_label": label,
            "product_meal": pmeal, "qty": qty, "amount_vat": vat, "amount_ex": ex, "memo": r.get("memo") or "",
            "category": r["category"], "major": r["major"], "kind": r.get("kind"),
            "comp": list(r.get("comp") or []), "incident": r.get("incident"),
        })
    by_cat = _pareto(list(cats.values()), total["amount_ex"])
    return {
        "total": total,
        "by_category": by_cat,
        "by_major": _pareto(list(majors.values()), total["amount_ex"]),
        "trend": {"buckets": keys,
                  "series": [{"category": b["category"], "values": [trend[b["category"]][k] for k in keys]}
                             for b in by_cat]},
        "comp": sorted(comps.values(), key=lambda b: -b["amount_ex"]),
        "incidents": sorted(incidents.values(), key=lambda b: -b["amount_ex"]),
        "items": sorted(items, key=lambda x: (x["work_date"], x["amount_ex"]), reverse=True),
    }


# ---------------------------------------------------------------- [P7-2b-5] 판매된 모든 상품 기준
MONEY = ("gross_revenue", "refund_amount", "net_revenue", "cancel_loss", "internal_net")


def line_money(lines) -> dict:
    """상품 행 → 배송 건 금액 (fact_stop_day와 같은 뜻). 직원식 = internal_net, 배송 취소 = cancel_loss(판매 − 환불)."""
    m = dict.fromkeys(MONEY, 0)
    for ln in lines:
        amt = int(ln.get("amount_ex") or 0)
        sg = -1 if ln["is_refund"] else 1
        if ln["is_internal"]:
            m["internal_net"] += sg * amt
        elif ln["cancelled"]:
            m["cancel_loss"] += sg * amt
        elif ln["is_refund"]:
            m["refund_amount"] += amt
        else:
            m["gross_revenue"] += amt
    m["net_revenue"] = m["gross_revenue"] - m["refund_amount"]
    return m


def apply_lines(stops, lines, line_days, region_of_addr) -> list[dict]:
    """line_days(배송 기록 있는 날)의 배송 건 금액 = 그 배송 건 상품 행 합 (stop_key = delivery_id).
    배송 건에 안 붙는 행은 (날짜, 주소, 고객사, 식사)별 '노선 미연결' 건으로 추가. 그 외 날짜는 그대로."""
    by: dict = {}
    for ln in lines:
        d = as_date(ln["work_date"])
        if d in line_days:
            did = None if ln.get("delivery_id") is None else str(ln["delivery_id"])
            by.setdefault((d, did), []).append(ln)
    out = []
    for s in stops:
        d = as_date(s["work_date"])
        if d not in line_days:
            out.append(s)
            continue
        out.append({**s, **line_money(by.pop((d, str(s.get("stop_key"))), []))})
    loose: dict = {}
    for ls in by.values():
        for ln in ls:
            k = (as_date(ln["work_date"]), ln.get("address_id"), ln.get("account_id"), ln.get("route_meal") or "lunch")
            loose.setdefault(k, []).append(ln)
    for (d, aid, cid, meal), ls in sorted(loose.items(), key=lambda kv: (kv[0][0], str(kv[0][1]), str(kv[0][2]), kv[0][3])):
        sido, gu = region_of_addr(aid)
        out.append({"work_date": d, "stop_key": f"unlinked:{d.isoformat()}:{aid}:{meal}", "unlinked": True, "meal": meal,
                    "manager_id": None, "manager_name": None, "address_id": aid, "account_id": cid, "address_name": None,
                    "sido": sido, "gu": gu, "is_internal": False, "cancelled": False,
                    "meals": 0, "lunch_meals": 0, "dinner_meals": 0, "lineups": {}, **line_money(ls)})
    return out


def lineup_rows(prod_lines, meal: str | None = "all") -> list[dict]:
    """라인업 표 (판매된 모든 상품). 주력 = by_lineup과 같은 키(전체 = 라인업 묶음, 중식/석식 = 상품 ID),
    기타 = 상품별 'p{id}'. qty = 판매 − 환불(직원식 포함, 배송 취소 제외), net_revenue = 직원식·취소 제외."""
    whole = meal in (None, "all")
    acc: dict[str, dict] = {}
    for ln in prod_lines:
        if ln["cancelled"] or (not whole and ln.get("meal") != meal):
            continue
        pid, lu = int(ln["product_id"]), ln.get("lineup")
        if lu:
            p = meal_rules.PRODUCTS.get(pid)
            key = lu if whole else str(pid)
            label = meal_rules.LINEUP_LABELS.get(lu, lu) if whole else (p[2] if p else ln.get("product_name"))
            group = lu
        else:
            key, label, group = f"p{pid}", ln.get("product_name") or f"상품 {pid}", "other"
        b = acc.get(key)
        if b is None:
            b = acc[key] = {"key": key, "label": label, "group": group, "_meals": set(), "_days": set(),
                            "qty": 0, "internal_qty": 0, "net_revenue": 0}
        sg = -1 if ln["is_refund"] else 1
        q = sg * int(ln.get("qty") or 0)
        b["qty"] += q
        if ln["is_internal"]:
            b["internal_qty"] += q
        else:
            b["net_revenue"] += sg * int(ln.get("amount_ex") or 0)
        b["_meals"].add(ln.get("meal"))
        b["_days"].add(as_date(ln["work_date"]))
    rows = []
    for b in acc.values():
        ms, days = b.pop("_meals"), b.pop("_days")
        b["meal"] = "mix" if len(ms) > 1 else next(iter(ms))
        b["data_days"] = len(days)
        rows.append(b)
    lu = sorted((r for r in rows if r["group"] != "other"),
                key=lambda r: (_GROUP_ORDER.index(r["group"]) if r["group"] in _GROUP_ORDER else 99, r["key"]))
    return lu + sorted((r for r in rows if r["group"] == "other"), key=lambda r: -r["net_revenue"])


# ---------------------------------------------------------------- [P7-2c-3] 총 식수 = 주력 식수 + 기타 상품 수량
ADJUST_PID = 0      # sale_line_calc 주문 합계 보정 행 (금액만, 수량 아님)


def other_totals(prod_lines, meal: str | None = "all") -> dict:
    """라인업 외 상품 수량 = 식수와 같은 규칙 (판매 수량 그대로, 환불 빼지 않음, 직원식 포함).
    주문 합계 보정 행 제외. 식사 = 상품 행 식사(기타 = 배송 건 식사)."""
    whole = meal in (None, "all")
    n = 0
    for ln in prod_lines:
        if ln["is_refund"] or ln.get("lineup") or int(ln["product_id"]) == ADJUST_PID:
            continue
        if not whole and ln.get("meal") != meal:
            continue
        n += int(ln.get("qty") or 0)
    return {"other_qty": n}


def add_total_meals(tot: dict, prod_lines, meal: str | None = "all") -> dict:
    """totals에 other_qty · total_meals(= meals + other_qty) 추가."""
    tot.update(other_totals(prod_lines or [], meal))
    tot["total_meals"] = int(tot.get("meals") or 0) + tot["other_qty"]
    return tot
