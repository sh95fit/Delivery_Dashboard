"""[P8-b-1e] 2026-11-29 이전 석식 복원 · 판정 기준 — 순수 함수 (DB 없음, 단위 테스트 대상).

배경 (측정 2026-12-22, 09-01~11-29)
- 11-29까지 배송 기록 식사(delivery.meal_type) = 전량 중식. 석식은 따로 배송했지만 배송 기록은 중식 1건뿐
- 상품 식사(meal_rules.PRODUCTS, 2·30·31 = 석식)는 정확 → 석식 상품이 든 날 = 석식 배송 1회 더 (운영 확인)
- A 석식 기록 따로 있음(비용 있음) · B 같은 고객사 다른 기록이 석식 운행(기린형, 매출만 중식 노선)
  C 중식·석식 한 기록(석식 운행 기록 없음) · D 석식만인 기록, 석식 분리 안 됨
- 금액(물류비·매출) 불변. 옮기는 것은 귀속(노선·방문 수)뿐. 석식 운행 추정 비용은 '추정·예상 포함'에서만

판정 기준 (비율·금액 함께) — 불확실 금액 = 추정 + 미귀속
- 판정 가능 = 비중 JUDGE_RATIO 미만 · 참고 = 비중 이상이나 JUDGE_AMOUNT 미만 · 판정 보류 = 둘 다 넘음
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from statistics import median

from app.services.analysis_calc import NO_KEY, ratio
from app.services.cost_alloc_calc import split_int
from app.services.route_return_calc import LEGACY_SPLIT_UNTIL

UNREC_KEY = -2
UNREC_NAME = "석식 노선 미기록 (2026-11-29 이전)"
JUDGE_RATIO = 1.0        # 퍼센트
JUDGE_AMOUNT = 100_000   # 원
KIND_LABEL = {"A": "석식 기록 따로 있음", "B": "같은 고객사 다른 기록이 석식 운행",
              "C": "중식·석식 한 기록 (석식 운행 기록 없음)", "D": "석식만인 기록 (석식 분리 안 됨)"}
STATE_LABEL = {"ok": "판정 가능", "note": "참고 (소액 불확실)", "hold": "판정 보류"}
MONTH_LABEL = {"hold": "판정 보류", "provisional": "잠정", "internal": "내부 확정 (외부 대사 전)", "fixed": "확정"}


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _k(v) -> int:
    return NO_KEY if v is None else int(v)


def dinner_stops(lines, until: date = LEGACY_SPLIT_UNTIL) -> dict:
    """fact_sale_line 행 → {(날짜, 배송 기록 키): {account_id, address_id, net, qty, lunch_qty}} — 석식 상품 있는 기록만.
    net = 석식 상품 판매 − 환불 (부가세 제외) · qty = 석식 판매 수량 · lunch_qty = 중식 라인업 수량. 취소·직원식 제외."""
    out: dict = {}
    for ln in lines:
        d = _d(ln["work_date"])
        if d > until or ln.get("cancelled") or ln.get("is_internal") or ln.get("delivery_id") is None:
            continue
        k = (d, str(ln["delivery_id"]))
        acc = ln.get("account_id")
        x = out.setdefault(k, {"account_id": None if acc is None else int(acc), "address_id": ln.get("address_id"),
                               "net": 0, "qty": 0, "lunch_qty": 0})
        amt, q, refund = int(ln.get("amount_ex") or 0), int(ln.get("qty") or 0), bool(ln.get("is_refund"))
        if ln.get("meal") == "dinner":
            x["net"] += -amt if refund else amt
            if not refund:
                x["qty"] += q
        elif not refund and ln.get("lineup"):
            x["lunch_qty"] += q
    return {k: v for k, v in out.items() if v["qty"] > 0}


def classify(dn: dict, split_keys: set, split_acc: set) -> list:
    """split_keys = {(날짜, 배송 기록 키)} 석식 분리 배송 건(dinner_split) · split_acc = {(날짜, 고객사)} 같은 날 그 고객사 석식 분리 건."""
    out = []
    for (d, sk), x in sorted(dn.items(), key=lambda t: (t[0][0], t[0][1])):
        if (d, sk) in split_keys:
            kind = "A"
        elif (d, x["account_id"]) in split_acc:
            kind = "B"
        elif x["lunch_qty"] > 0:
            kind = "C"
        else:
            kind = "D"
        out.append({**x, "work_date": d, "stop_key": sk, "kind": kind})
    return out


def route_moves(items: list, stop_mgr: dict, split_mgrs: dict) -> list:
    """노선 매출·식수 이동 [{work_date, account_id, address_id, key, net, meals}] — net·meals 합 = 0.
    B = 중식 기록 노선 → 석식 운행 노선(석식 식수 비중) · C·D = 중식 기록 노선 → UNREC_KEY.
    stop_mgr = {(날짜, 배송 기록 키): 노선}, split_mgrs = {(날짜, 고객사): {노선: 석식 식수}}."""
    out = []
    for it in items:
        if it["kind"] not in ("B", "C", "D") or not (it["net"] or it["qty"]):
            continue
        d, acc = it["work_date"], it["account_id"]
        src = _k(stop_mgr.get((d, it["stop_key"])))
        tg = (split_mgrs.get((d, acc)) or {}) if it["kind"] == "B" else {}   # [P8-b-1e-2] B만
        ks = sorted(tg)
        if ks:
            w = [tg[k] for k in ks]
            dst = list(zip(ks, split_int(it["net"], w), split_int(it["qty"], w)))
        else:
            dst = [(UNREC_KEY, it["net"], it["qty"])]
        moved = [(k, n, q) for k, n, q in dst if k != src]
        if not moved:
            continue
        base = {"work_date": d, "account_id": acc, "address_id": it.get("address_id")}
        out.append({**base, "key": src, "net": -sum(n for _, n, _ in moved), "meals": -sum(q for _, _, q in moved)})
        out += [{**base, "key": k, "net": n, "meals": q} for k, n, q in moved]
    return out


def extra_visits(items: list) -> dict:
    """C·D = 석식 상품 있는 날 방문 1회 더 → {고객사: 날 수}."""
    days = defaultdict(set)
    for it in items:
        if it["kind"] in ("C", "D"):
            days[it["account_id"]].add(it["work_date"])
    return {a: len(v) for a, v in days.items()}


def est_dinner(items: list, post: dict, fallback=None) -> dict:
    """C·D 석식 운행 추정 직접비 = 고객사 11-30 이후 석식 방문 직접비 중앙값 × 석식일 (표본 없으면 전체 중앙값).
    post = {고객사: [방문 직접비, ...]}. 반환 {고객사: {days, unit, amount, sampled, by_month}}."""
    days = defaultdict(set)
    for it in items:
        if it["kind"] in ("C", "D"):
            days[it["account_id"]].add(it["work_date"])
    allv = [v for vs in post.values() for v in vs]
    fb = fallback if fallback is not None else (median(allv) if allv else 0)
    out = {}
    for a, ds in days.items():
        vs = post.get(a) or []
        unit = median(vs) if vs else fb
        bm: dict = defaultdict(int)
        for d in ds:
            bm[d.strftime("%Y-%m")] += 1
        out[a] = {"days": len(ds), "unit": round(unit), "amount": round(unit * len(ds)), "sampled": bool(vs),
                  "by_month": {m: round(unit * n) for m, n in sorted(bm.items())}}
    return out


def judge(cost, uncertain) -> dict:
    """판정 상태. cost = 기록 비용 + 추정 (실제에 가까운 분모), uncertain = 추정 + 미귀속."""
    u = max(int(uncertain or 0), 0)
    if u == 0:
        return {"state": "ok", "ratio": 0.0, "amount": 0}
    c = int(cost or 0)
    r = round(u * 100 / c, 2) if c > 0 else None
    if r is not None and r < JUDGE_RATIO:
        st = "ok"
    elif u < JUDGE_AMOUNT:
        st = "note"
    else:
        st = "hold"
    return {"state": st, "ratio": r, "amount": u}


def attr_judge(cost, net, dinner, unrec) -> dict:
    """[P8-b-1e-4a] 비교(귀속) 판정 — 석식 귀속 추정(비용 ÷ 물류비) · 담당 미기록 매출(÷ 노선 매출) 중 나쁜 쪽.
    월 합계 판정(month_status)과 별개: 귀속은 합계를 바꾸지 않음."""
    c, r = judge(cost, dinner), judge(net, unrec)
    order = {"ok": 0, "note": 1, "hold": 2}
    w = c if order[c["state"]] >= order[r["state"]] else r
    return {"state": w["state"], "label": STATE_LABEL[w["state"]], "cost": c, "rev": r}


def month_status(cost_total, checks: list, uncertain, reconciled: bool = False) -> dict:
    """월 상태. checks = [{key, label, ok}] 필수 점검 (근무 마감·배분 저장·검산 등). 외부 대사(R-3) 전 최고 = 내부 확정."""
    bad = [c for c in checks if not c.get("ok")]
    j = judge(cost_total, uncertain)
    if bad:
        st = "hold"
    elif j["state"] == "hold":
        st = "provisional"
    elif not reconciled:
        st = "internal"
    else:
        st = "fixed"
    return {"state": st, "label": MONTH_LABEL[st], "judge": j, "failed": [c.get("label") for c in bad]}
# ---------------------------------------------------------------- [P8-b-1e-2] 화면 연결용
def _blank_row(k: int, name: str) -> dict:
    return {"key": k, "name": name, "net_revenue": 0, "stops": 0, "direct": 0, "ops": 0, "exc": 0, "internal_cost": 0,
            "meals": 0, "dist_m": 0, "drive_ms": 0, "fuel": 0, "charge": 0, "kinds": [], "cost": 0,
            "contribution": 0, "cost_rate": None, "contribution_direct": 0, "cost_rate_direct": None,
            "unit_total": None, "unit_direct": None, "dist_km": 0.0, "drive_min": 0}


def _refresh(r: dict) -> None:
    net, cost, d = int(r["net_revenue"]), int(r.get("cost") or 0), int(r.get("direct") or 0)
    r["contribution"], r["cost_rate"] = net - cost, ratio(cost, net)
    r["contribution_direct"], r["cost_rate_direct"] = net - d, ratio(d, net)


def apply_moves(rows: list, moves: list) -> int:
    """노선 순위 행(rank_managers 결과)에 매출·식수 이동 반영. 비용 칸 불변 · 순매출 합계 불변.
    UNREC_KEY = 미기록 행(비용 없음: 운행비는 실제 운행 노선 물류비에 이미 있음). 반환 = 이동 줄 수."""
    if not moves:
        return 0
    net, meals = defaultdict(int), defaultdict(int)
    for m in moves:
        net[m["key"]] += int(m["net"])
        meals[m["key"]] += int(m["meals"])
    by = {r["key"]: r for r in rows}
    for k in net:
        if k not in by:
            by[k] = _blank_row(k, UNREC_NAME if k == UNREC_KEY else f"계정 {k}")
            rows.append(by[k])
    for k, v in net.items():
        r = by[k]
        if k == UNREC_KEY:
            r["unrec"] = True
            r["net_revenue"] += v
            r["meals"] += meals[k]
            r["contribution"] = r["contribution_direct"] = r["net_revenue"]
            continue
        r.setdefault("orig_net", int(r["net_revenue"]))
        r.setdefault("orig_rate", ratio(int(r.get("cost") or 0), int(r["net_revenue"])))
        r["moved_net"] = r.get("moved_net", 0) + v
        r["moved_meals"] = r.get("moved_meals", 0) + meals[k]
        r["net_revenue"] += v
        r["meals"] = int(r.get("meals") or 0) + meals[k]
        _refresh(r)
    return len(moves)


def apply_judge(rows: list, est: dict) -> dict:
    """고객사 순위 행에 석식 운행 추정 직접비(dinner_est)·판정(judge). 비용 칸 불변. 반환 {상태: 건수}."""
    cnt: dict = defaultdict(int)
    for r in rows:
        e = int(est.get(r["key"], 0))
        if not e:
            continue
        j = judge(int(r.get("cost") or 0) + e, e)
        r["dinner_est"] = e
        r["judge"] = {**j, "label": STATE_LABEL[j["state"]], "reason": "2026-11-29 이전 석식 운행 기록 없음 (추정)"}
        cnt[j["state"]] += 1
    return dict(cnt)

# ---------------------------------------------------------------- [P8-b-1e-4b] 다른 화면 표시용
def dinner_in(rows: list, until=LEGACY_SPLIT_UNTIL) -> dict:
    """석식 상품이 중식 배송 기록에 붙은 순매출 → 노선·고객사별 합 (표시 전용 · 금액 이동 없음).
    rows = [{work_date, manager_id, account_id, net}]. until 이전 = 과거 기록(legacy), 이후 = 기록 누락(post)."""
    by_mgr: dict = defaultdict(int)
    by_acc: dict = defaultdict(int)
    legacy = post = 0
    for r in rows:
        n = int(r.get("net") or 0)
        if not n:
            continue
        if _d(r["work_date"]) <= until:
            legacy += n
        else:
            post += n
        by_mgr[_k(r.get("manager_id"))] += n
        by_acc[_k(r.get("account_id"))] += n
    return {"legacy": legacy, "post": post, "total": legacy + post,
            "by_mgr": {k: v for k, v in by_mgr.items() if v}, "by_acc": {k: v for k, v in by_acc.items() if v}}


def dinner_text(d, meal: str = "all"):
    """화면 안내 문구 (데이터 사실만). 0원·없음 = None."""
    if not d or not d.get("total"):
        return None
    parts = []
    if d.get("legacy"):
        where = {"lunch": "중식 탭 매출에 포함", "dinner": "석식 탭에서 빠지고 중식 탭에 포함"}.get(meal, "중식 배송 기록(노선)에 포함")
        parts.append(f"석식 상품 매출 {d['legacy']:,}원이 {where} — 2026-11-29 이전은 배송 기록이 중식 1건뿐이라 "
                     "석식 운행 노선을 기록으로 알 수 없음 (금액·합계는 그대로, 노선·식사 귀속만 다름)")
    if d.get("post"):
        parts.append(f"2026-11-30 이후 석식 상품 매출 {d['post']:,}원이 중식 배송 기록에 붙음 — 석식 배송 기록 누락 확인 필요")
    return " · ".join(parts)

# END analysis_basis_calc.py
