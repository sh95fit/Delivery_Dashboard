"""[P8-a-22] 매출·비용 분석 — 유류비 추정(마감 후 미추적)·예상(마감 전) 참고 금액 나누기. 순수 함수 (DB 없음).

- 원천 = fact_cost_day.fuel_proxy · fuel_plan (물류비 화면과 같은 값, 물류비 합계 밖)
- 노선 몫 = 날짜×노선 금액 그대로 / 고객사 몫 = 그날 그 노선 배분 줄의 이동 거리(dist_m) 비중
  (유류비 배분 = NAVER 거리 m당과 같은 방식). 배송 건 아닌 줄(복귀 등)·배분 줄 없는 날 = 노선 공통, 직원식 = 따로
- 저장값·물류비·배분은 바꾸지 않음. 화면 '추정·예상 포함'에서만 더해 봄
"""
from __future__ import annotations

import math
from datetime import date

NO_KEY = -1


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def split(total: int, weights: list) -> list[int]:
    """total을 weights 비중으로 원 단위 분배 (큰 나머지 순). 합 = total. 가중치 합 0이면 균등."""
    n = len(weights)
    if n == 0:
        return []
    w = [max(float(x or 0), 0.0) for x in weights]
    s = sum(w)
    if s <= 0:
        w, s = [1.0] * n, float(n)
    raw = [total * x / s for x in w]
    out = [math.floor(r) for r in raw]
    rest = total - sum(out)
    for i in sorted(range(n), key=lambda i: (-(raw[i] - out[i]), i))[:rest]:
        out[i] += 1
    return out


def build(est_rows, alloc_rows) -> dict:
    md, basis = {}, {}
    for r in est_rows:
        p, q = int(r.get("fuel_proxy") or 0), int(r.get("fuel_plan") or 0)
        if not (p or q):
            continue
        key = (_d(r["work_date"]), int(r["manager_key"]))
        md[key] = md.get(key, 0) + p + q
        b = basis.setdefault(key[1], {"key": key[1], "name": None, "days": 0, "proxy": 0, "plan": 0, "route_m": 0})
        b["days"] += 1
        b["proxy"] += p
        b["plan"] += q
        b["route_m"] += int(r.get("route_m") or 0)
        b["name"] = r.get("manager_name") or b["name"]
    rows_of = {}
    for r in alloc_rows:
        if r.get("extra_kind") == "ops_over":
            continue
        key = (_d(r["work_date"]), int(r["manager_key"]))
        if key in md:
            rows_of.setdefault(key, []).append(r)
    by_day, by_mgr, by_acc = {}, {}, {}
    internal = common = 0
    for (d, k), amt in sorted(md.items()):
        by_day[d.isoformat()] = by_day.get(d.isoformat(), 0) + amt
        by_mgr[k] = by_mgr.get(k, 0) + amt
        rows = rows_of.get((d, k)) or []
        if not rows:
            common += amt
            continue
        for r, v in zip(rows, split(amt, [r.get("dist_m") or 0 for r in rows])):
            if not v:
                continue
            if r.get("row_kind") != "stop":
                common += v
            elif r.get("is_internal"):
                internal += v
            else:
                a = NO_KEY if r.get("account_id") is None else int(r["account_id"])
                by_acc[a] = by_acc.get(a, 0) + v
    out_basis = []
    for b in sorted(basis.values(), key=lambda b: -(b["proxy"] + b["plan"])):
        km = round(b.pop("route_m") / 1000, 1)
        out_basis.append({**b, "km": km, "per_km": round((b["proxy"] + b["plan"]) / km) if km else None})
    proxy = sum(b["proxy"] for b in out_basis)
    plan = sum(b["plan"] for b in out_basis)
    return {"total": proxy + plan, "proxy": proxy, "plan": plan, "by_day": by_day, "by_mgr": by_mgr,
            "by_acc": by_acc, "internal": internal, "common": common, "basis": out_basis}


def view(e):
    """화면 응답용 (고객사·노선별 dict는 순위 줄에 붙이므로 뺌) + 검산."""
    if not e:
        return None
    return {**{k: e[k] for k in ("total", "proxy", "plan", "by_day", "internal", "common", "basis")},
            "acc_sum": sum(e["by_acc"].values()), "mgr_diff": sum(e["by_mgr"].values()) - e["total"]}
