"""[P9-1] 신규 배송지 시뮬레이션 — 순수 함수 (DB·네트워크 없음 → 단위 테스트 대상).

측정 근거 (P9-0: 2026-09~11 구간 23,626개 · P9-0b: 2026-11)
- 운전 시간: 직선 300m 미만 = 직선 1km당 12.98분 / 이상 = 2.31 + 4.02 × 직선km
  (11월 홀수 id 검산 오차 중앙 0.9~1.4분, 3~10km 4.6분)
- 도로 거리 = 직선 × 거리 구간별 도로/직선 배수 중앙 (2.49 · 1.68 · 1.47 · 1.45 · 1.52)
- 머무는 시간 4.5분 (p25 2.6 · p75 7.1) / 30m 안 = 같은 건물 (운전 0)
- 끼워 넣기 두 구간 합 오차 중앙 2.4 · p75 3.7 · p90 5.7분 → 남는 여유 6분 이상 = 안전, 범위 = 중앙 ± 3.7분

하루 계획 plan = {key, day, wd, mid, origin: (lat, lng), stops: [stop]}
stop = {id, name, lat, lng, done: 완료 분(0시 기준), target: 희망 분 | None, leg_min: 앞 지점 → 여기 운전 분,
        leg_km: 앞 지점 → 여기 도로 km, new: 신규 여부}
후보 cand = {id, name, lat, lng, target: 희망 분 | None, dwell: 분 | None, daily_revenue: 원, weekdays: [0~6]}
"""
from __future__ import annotations

import math

SHORT_M = 300
SHORT_MIN_PER_KM = 12.98
FIT_A, FIT_B = 2.31, 4.02
SAME_M = 30
DWELL_MIN = 4.5
ERR_P75, ERR_P90 = 3.7, 5.7
SAFE_MIN = 6.0
ROAD_RATIO = ((300, 2.49), (1000, 1.68), (3000, 1.47), (10000, 1.45), (float("inf"), 1.52))
OK_SHARE = 0.8      # 종합 추천 = 시간 조건 지킨 날 80% 이상
FEW_SHARE = 0.5     # 기준 운행일의 절반 미만 = 운행 적은 노선 (대신·임시) → 종합 추천 제외
NEAR_M = 1000
# [P9-1b] 추가 시간 = (추정 앞→신규 + 추정 신규→뒤 − 추정 앞→뒤) × 실측 배율 + 머무는 시간
#   P9-1은 추정 구간에서 실측(NAVER) 앞→뒤를 빼서 음수 → 0분·0원 (확인: 공용3 +0.0분, 이용희 +1.7분인데 +2.89km)
#   배율 = 실측 앞→뒤 / 추정 앞→뒤, 0.8~2.5 제한 (추정 0.5 미만이면 1) → 추가 시간 ≥ 머무는 시간
RATIO_LO, RATIO_HI, MIN_EST = 0.8, 2.5, 0.5


def _ratio(actual, est):
    if not actual or est < MIN_EST:
        return 1.0
    return min(max(float(actual) / est, RATIO_LO), RATIO_HI)


def straight_m(a_lat, a_lng, b_lat, b_lng) -> float:
    p1, p2 = math.radians(float(a_lat)), math.radians(float(b_lat))
    dp, dl = p2 - p1, math.radians(float(b_lng) - float(a_lng))
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def drive_min(m: float) -> float:
    if m < SAME_M:
        return 0.0
    if m < SHORT_M:
        return m / 1000 * SHORT_MIN_PER_KM
    return FIT_A + FIT_B * m / 1000


def road_km(m: float) -> float:
    if m < SAME_M:
        return 0.0
    for hi, r in ROAD_RATIO:
        if m < hi:
            return m * r / 1000
    return m * ROAD_RATIO[-1][1] / 1000


def hm_to_min(v) -> int | None:
    if v is None:
        return None
    s = str(v).strip()
    try:
        h, m = s[:5].split(":")[:2]
        h, m = int(h), int(m)
    except ValueError:
        return None
    if not (0 <= h < 24 and 0 <= m < 60):
        return None
    return h * 60 + m


def min_to_hm(x) -> str | None:
    if x is None:
        return None
    x = int(round(x))
    return f"{x // 60:02d}:{x % 60:02d}"


def _q(vals, p):
    v = sorted(x for x in vals if x is not None)
    if not v:
        return None
    return v[min(len(v) - 1, int(p * (len(v) - 1) + 0.5))]


def _slack(s):
    return None if s.get("target") is None else s["target"] - s["done"]


def day_min_slack(plan):
    v = [x for x in (_slack(s) for s in plan["stops"]) if x is not None]
    return min(v) if v else None


def try_insert(plan: dict, cand: dict) -> dict | None:
    """하루 계획의 모든 순서 사이에 넣어 보고 가장 나은 위치 1개.
    순위 = (새로 늦는 곳 있음, 추가 지연 분, 추가 시간 분). 새로 늦음 = 원래 제시간(여유 0 이상)이던 곳이 늦어짐 또는 신규가 늦음.
    이미 늦던 곳은 추가 지연 분에만 더함 (판정 실패로 보지 않음)."""
    stops = plan["stops"]
    if not stops:
        return None
    dw = DWELL_MIN if cand.get("dwell") is None else float(cand["dwell"])
    tgt = cand.get("target")
    o = plan["origin"]
    slacks = [_slack(s) for s in stops]
    best = None
    for k in range(len(stops) + 1):
        if k == 0:
            p_lat, p_lng = o[0], o[1]
            p_done = stops[0]["done"] - stops[0]["leg_min"] - DWELL_MIN
        else:
            p = stops[k - 1]
            p_lat, p_lng, p_done = p["lat"], p["lng"], p["done"]
        m1 = straight_m(p_lat, p_lng, cand["lat"], cand["lng"])
        a1, km1 = drive_min(m1), road_km(m1)
        if k < len(stops):
            n = stops[k]
            m2 = straight_m(cand["lat"], cand["lng"], n["lat"], n["lng"])
            a2, km2 = drive_min(m2), road_km(m2)
            m0 = straight_m(p_lat, p_lng, n["lat"], n["lng"])
            e0, k0 = drive_min(m0), road_km(m0)
            f, fk = _ratio(n["leg_min"], e0), _ratio(n["leg_km"], k0)
            delta = max(a1 + a2 - e0, 0.0) * f + dw
            dkm = max(km1 + km2 - k0, 0.0) * fk
        else:
            a2 = km2 = None
            f = fk = 1.0
            delta, dkm = a1 + dw, km1
        done = p_done + a1 + dw
        new_slack = None if tgt is None else tgt - done
        down = [x for x in slacks[k:] if x is not None]
        newly = sum(1 for x in down if 0 <= x < delta)
        late_add = sum(max(0.0, delta - max(x, 0.0)) for x in down)
        if new_slack is not None:
            late_add += max(0.0, -new_slack)
        down_min = (min(down) - delta) if down else None
        after = [x for x in (new_slack, down_min) if x is not None]
        after_min = min(after) if after else None
        fail = newly > 0 or (new_slack is not None and new_slack < 0)
        r = {"k": k, "delta": delta, "dkm": dkm, "a1": a1, "km1": km1, "a2": a2, "km2": km2, "done": done,
             "new_slack": new_slack, "down_min": down_min, "after_min": after_min, "late_add": late_add,
             "newly": newly, "fail": fail, "safe": (not fail) and (after_min is None or after_min >= SAFE_MIN),
             "dwell": dw, "f": f, "fk": fk}
        key = (fail, round(late_add, 3), round(delta, 3), k)
        if best is None or key < best[0]:
            best = (key, r)
    return best[1]


def apply_insert(plan: dict, cand: dict, ins: dict) -> dict:
    """끼워 넣은 새 계획 (원본은 바꾸지 않음). 뒤 배송지 완료 시각 += 추가 시간."""
    k, old = ins["k"], plan["stops"]
    new = {"id": cand.get("id"), "aids": [], "name": cand.get("name"), "lat": float(cand["lat"]),
           "lng": float(cand["lng"]), "done": ins["done"], "target": cand.get("target"),
           "leg_min": ins["a1"] * ins.get("f", 1.0), "leg_km": ins["km1"] * ins.get("fk", 1.0), "new": True}
    stops = list(old[:k]) + [new]
    for i, s in enumerate(old[k:]):
        s2 = dict(s)
        s2["done"] = s["done"] + ins["delta"]
        if i == 0 and ins["a2"] is not None:
            s2["leg_min"], s2["leg_km"] = ins["a2"] * ins.get("f", 1.0), ins["km2"] * ins.get("fk", 1.0)
        stops.append(s2)
    return {**plan, "stops": stops}


def _pt(s):
    return None if s is None else {"lat": s["lat"], "lng": s["lng"], "name": s.get("name")}


def summarize(plans: list[dict], cand: dict) -> dict | None:
    """노선 하나의 운행일마다 끼워 넣기 → 날짜 분포 요약 + 중앙값에 가장 가까운 날 예시."""
    wds = cand.get("weekdays")
    res = []
    for p in plans:
        if wds and p.get("wd") not in wds:
            continue
        ins = try_insert(p, cand)
        if ins is not None:
            res.append((p, ins))
    if not res:
        return None
    ds = [i["delta"] for _, i in res]
    ok = sum(1 for _, i in res if not i["fail"])
    safe = sum(1 for _, i in res if i["safe"])
    afters = [i["after_min"] for _, i in res if i["after_min"] is not None]
    med = _q(ds, .5)
    p, ins = min(res, key=lambda x: (abs(x[1]["delta"] - med), x[0]["day"]))
    k = ins["k"]
    prev = p["stops"][k - 1] if k > 0 else {"lat": p["origin"][0], "lng": p["origin"][1], "name": "출발지"}
    nxt = p["stops"][k] if k < len(p["stops"]) else None
    return {"n": len(res), "ok": ok, "safe": safe, "fail": len(res) - ok,
            "ok_share": ok / len(res), "safe_share": safe / len(res),
            "delta_med": med, "delta_lo": max(med - ERR_P75, 0.0), "delta_hi": med + ERR_P75,
            "delta_p25": _q(ds, .25), "delta_p75": _q(ds, .75),
            "dkm_med": _q([i["dkm"] for _, i in res], .5),
            "after_med": _q(afters, .5), "late_med": _q([i["late_add"] for _, i in res], .5),
            "sample": {"day": p["day"], "k": k, "n_stops": len(p["stops"]), "delta": ins["delta"],
                       "new_slack": ins["new_slack"], "eta": min_to_hm(ins["done"]),
                       "prev": _pt(prev), "next": _pt(nxt)}}


def near_stats(plans: list[dict], cand: dict) -> dict:
    """노선 배송지(2일 이상 간 곳, 없으면 전체)까지 최단 직선 거리 · 1km 안 배송지 수."""
    seen: dict = {}
    for p in plans:
        for s in p["stops"]:
            if s.get("new"):
                continue
            k = (round(s["lat"], 5), round(s["lng"], 5))
            v = seen.setdefault(k, {"days": set(), "name": s.get("name")})
            v["days"].add(p["day"])
    pool = [(k, v) for k, v in seen.items() if len(v["days"]) >= 2] or list(seen.items())
    if not pool:
        return {"near_m": None, "near_n": 0, "near_name": None}
    ds = [(straight_m(k[0], k[1], cand["lat"], cand["lng"]), v["name"]) for k, v in pool]
    m, nm = min(ds, key=lambda x: x[0])
    return {"near_m": m, "near_n": sum(1 for x in ds if x[0] <= NEAR_M), "near_name": nm}


SUPPORT_SHARE = 0.5   # [P9-1c] 다른 노선이 주로 가는 배송지 방문이 절반 넘음 = 대신·임시 노선 (P8-b-2j-7: 최재경 99%·최정길 92%)


def support_mids(plans_by_mid: dict, share: float = SUPPORT_SHARE) -> set:
    """배송지별 주 담당 = 가장 많은 날 간 노선(동률이면 모두). 방문 중 주 담당이 아닌 곳이 share 초과 = 대신 노선."""
    days: dict = {}
    for mid, plans in plans_by_mid.items():
        for p in plans:
            for st in p["stops"]:
                if st.get("new"):
                    continue
                for a in (st.get("aids") or [st.get("id")]):
                    if a is not None:
                        days.setdefault(a, {}).setdefault(mid, set()).add(p["day"])
    main = {}
    for a, by in days.items():
        top = max(len(v) for v in by.values())
        main[a] = {m for m, v in by.items() if len(v) == top}
    out = set()
    for mid, plans in plans_by_mid.items():
        n = other = 0
        for p in plans:
            for st in p["stops"]:
                if st.get("new"):
                    continue
                aids = [a for a in (st.get("aids") or [st.get("id")]) if a is not None]
                if not aids:
                    continue
                n += 1
                other += all(mid not in main[a] for a in aids)
        if n and other / n > share:
            out.add(mid)
    return out


def _totals(cost_by_mid: dict) -> tuple:
    ok = [c for c in cost_by_mid.values() if c.get("cost_day") and c.get("rev_day")]
    return sum(c["cost_day"] for c in ok), sum(c["rev_day"] for c in ok)


def route_row(mid, plans, cand, cost_by_mid, names, n_days, sup, tot) -> dict | None:
    """노선 하나 판정. [P9-1c] new_ratio = 신규 고객사 자체 물류비율(추가 비용 / 하루 매출),
    d_total = 회사 전체 물류비율 변화 (노선 비율 변화 d_ratio는 참고 — 원래 비율 높은 노선일수록 크게 떨어지는 희석 효과)."""
    s = summarize(plans, cand)
    if s is None:
        return None
    new_rev = float(cand.get("daily_revenue") or 0)
    c = cost_by_mid.get(mid) or {}
    cpm, fpk = c.get("cost_per_min"), c.get("fuel_per_km")
    add_cost = s["delta_med"] * cpm if cpm is not None else None
    add_fuel = s["dkm_med"] * fpk if fpk is not None else None
    cd, rd = c.get("cost_day"), c.get("rev_day")
    rb = cd / rd if cd and rd else None
    ra = (cd + (add_cost or 0)) / ((rd or 0) + new_rev) if cd is not None and (rd or 0) + new_rev > 0 else None
    tc, tr = tot
    return {"mid": mid, "name": names.get(mid, str(mid)), "route_days": len(plans),
            "few": len(plans) < FEW_SHARE * n_days, "support": mid in sup, **s, **near_stats(plans, cand),
            "add_cost": add_cost, "add_fuel": add_fuel, "ratio_before": rb, "ratio_after": ra,
            "d_ratio": (ra - rb) if ra is not None and rb is not None else None,
            "new_ratio": add_cost / new_rev if add_cost is not None and new_rev > 0 else None,
            "d_total": ((tc + add_cost) / (tr + new_rev) - tc / tr) if add_cost is not None and tr > 0 else None}


def route_rows(plans_by_mid: dict, cand: dict, cost_by_mid: dict, names: dict, n_days: int,
               support: set | None = None) -> list[dict]:
    sup = support_mids(plans_by_mid) if support is None else support
    tot = _totals(cost_by_mid)
    rows = []
    for mid, plans in plans_by_mid.items():
        r = route_row(mid, plans, cand, cost_by_mid, names, n_days, sup, tot)
        if r is not None:
            rows.append(r)
    return rows


def _nl(v):
    return (v is None, v if v is not None else 0)


CRITERIA = (
    ("near", "가장 가까운 노선", lambda r: _nl(r["near_m"]) + (-r["near_n"],)),
    ("delay", "지연 최소", lambda r: (-r["ok_share"], r["late_med"], r["delta_med"])),
    ("move", "이동 증가 최소", lambda r: (r["delta_med"], r["dkm_med"])),
    ("cost", "물류 효율", lambda r: _nl(r["add_cost"]) + _nl(r["dkm_med"])),   # [P9-1c] 추가 비용 = 회사 전체 비율 변화와 같은 순위
    ("slack", "여유 최대", lambda r: _nl(None if r["after_med"] is None else -r["after_med"]) + (r["delta_med"],)),
)


def recommend(rows: list[dict]) -> dict:
    """기준별 1·2순위 + 종합 (시간 조건 80% 이상 · 운행 적은 노선 제외 중 순위 합 최소)."""
    out = {"criteria": [], "overall": None, "reason": None}
    if not rows:
        out["reason"] = "평가할 운행일 없음 (요일·기간 확인)"
        return out
    ranks: dict = {}
    for key, label, fn in CRITERIA:
        order = sorted(rows, key=lambda r: (r["few"] or r.get("support", False), fn(r), r["mid"]))   # [P9-1b·1c] 운행 적은·대신 노선은 뒤로
        for i, r in enumerate(order):
            ranks.setdefault(r["mid"], {})[key] = i + 1
        out["criteria"].append({"key": key, "label": label, "first": order[0]["mid"],
                                "second": order[1]["mid"] if len(order) > 1 else None})
    el = set()
    for r in rows:
        r["ranks"] = ranks[r["mid"]]
        r["score"] = sum(ranks[r["mid"]].values())
        r["eligible"] = r["ok_share"] >= OK_SHARE and not r["few"] and not r.get("support", False)
        if r["eligible"]:
            el.add(r["mid"])
    pool = [r for r in rows if r["mid"] in el]
    if pool:
        out["overall"] = min(pool, key=lambda r: (r["score"], r["delta_med"], r["mid"]))["mid"]
    else:
        out["reason"] = f"시간 조건을 지킨 날 {int(OK_SHARE * 100)}% 이상인 담당 노선 없음"
    return out


def assign_all(plans_by_mid: dict, cands: list[dict], cost_by_mid: dict, names: dict, n_days: int) -> dict:
    """여러 곳 순차 배치 (regret): 1·2위 노선 추가 시간 차가 가장 큰 곳부터 넣고, 넣은 결과로 다음 곳 판정.
    [P9-1c] 대신 노선 제외 · 노선별 결과 재사용 (넣은 노선만 다시 계산 — 10곳 약 8초 → 약 2초 예상)."""
    plans = {m: list(ps) for m, ps in plans_by_mid.items()}
    sup = support_mids(plans_by_mid)
    tot = _totals(cost_by_mid)
    memo: dict = {}
    left, steps = list(cands), []
    while left:
        pick = None
        for c in left:
            rows = []
            for mid, ps in plans.items():
                k = (id(c), mid)
                if k not in memo:
                    memo[k] = route_row(mid, ps, c, cost_by_mid, names, n_days, sup, tot)
                if memo[k] is not None:
                    rows.append(memo[k])
            if not rows:
                continue
            el = [r for r in rows if r["ok_share"] >= OK_SHARE and not r["few"] and not r["support"]]
            pool = sorted(el or rows, key=lambda r: (r["few"] or r["support"], -r["ok_share"], r["delta_med"], r["mid"]))
            regret = pool[1]["delta_med"] - pool[0]["delta_med"] if len(pool) > 1 else float("inf")
            t = c.get("target")
            key = (-regret, t if t is not None else 10 ** 9, str(c.get("id")))
            if pick is None or key < pick[0]:
                pick = (key, c, pool[0], bool(el), regret)
        if pick is None:
            for c in left:
                steps.append({"id": c.get("id"), "name": c.get("name"), "mid": None, "route": None,
                              "reason": "평가할 운행일 없음", "order": len(steps) + 1})
            break
        _, c, r, ok, regret = pick
        wds = c.get("weekdays")
        new_ps = []
        for p in plans[r["mid"]]:
            if wds and p.get("wd") not in wds:
                new_ps.append(p)
                continue
            ins = try_insert(p, c)
            new_ps.append(apply_insert(p, c, ins) if ins else p)
        plans[r["mid"]] = new_ps
        for k in [k for k in memo if k[1] == r["mid"]]:
            memo.pop(k)
        steps.append({"id": c.get("id"), "name": c.get("name"), "mid": r["mid"], "route": r["name"],
                      "delta_med": r["delta_med"], "ok_share": r["ok_share"], "eligible": ok,
                      "regret": None if math.isinf(regret) else regret, "order": len(steps) + 1})
        left = [x for x in left if x is not c]
    return {"steps": steps, "plans": plans}
