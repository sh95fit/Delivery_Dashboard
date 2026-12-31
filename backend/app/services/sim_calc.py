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
OK_SHARE = 0.8      # [P9-4a] 종합 제외에 쓰지 않음 — 시각 미입력 경고(sens_warn) 기준만
FEW_SHARE = 0.5     # 기준 운행일의 절반 미만 = 운행 적은 노선 (대신·임시) → 종합 추천 제외
NEAR_M = 1000
# [P9-1g] 지연 = 완료 기록이 희망 시각(배송지 delivery_time)보다 1분 이상 늦음 — 관제 route_leg_calc.LATE_MIN = 1과 같은 기준
#   P9-1g-0(12-02~12-29): 희망 시각은 배송지마다 1개 고정(점심 557/557), 점심 98.5% 제시간 → 이 시각까지 완료하는 마감
LATE_GRACE = 1.0
TIGHT_SAFE = 0.5    # 추천 노선 안전 비율이 이보다 낮으면 빠듯 (조정안 대상)
SENS_TIMES = ("11:00", "11:30", "12:00", "12:30", "13:00")   # 신규 희망 시각 미입력 → 시각별 가능 여부 (점심 희망 시각 상위)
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


def _late(x) -> bool:
    """[P9-1g] 여유 x분이 지연인지 (1분 미만 늦음 = 제시간). None = 시간 조건 없음."""
    return x is not None and x <= -LATE_GRACE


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
    ex = float(cand.get("extra") or 0.0)   # [P9-4c] 실제 경로(NAVER) 보정 분 (노선 대표 날 실제 - 추정)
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
        if ex:
            delta = max(delta + ex, dw)
        done = p_done + a1 + dw + max(ex, 0.0)
        new_slack = None if tgt is None else tgt - done
        down = [x for x in slacks[k:] if x is not None]
        newly = sum(1 for x in down if not _late(x) and _late(x - delta))   # [P9-1g] 1분 기준
        late_add = sum(max(0.0, delta - max(x, 0.0)) for x in down)
        if new_slack is not None:
            late_add += max(0.0, -new_slack)
        down_min = (min(down) - delta) if down else None
        after = [x for x in (new_slack, down_min) if x is not None]
        after_min = min(after) if after else None
        fail = newly > 0 or _late(new_slack)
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


def route_seq(plan: dict, cand: dict, ins: dict) -> list[dict]:
    """[P9-4c] 대표 날 배송 순서 = 출발지(0) -> ... -> 신규 -> ... (도착 추정 · 희망 · 여유 · 상태 origin/ok/new/late/base_late)."""
    q = apply_insert(plan, cand, ins)
    o, k = plan["origin"], ins["k"]
    base = [_slack(s) for s in plan["stops"]]
    out = [{"no": 0, "name": "출발지", "lat": float(o[0]), "lng": float(o[1]), "eta": None, "target": None,
            "slack": None, "new": False, "state": "origin"}]
    for i, s in enumerate(q["stops"]):
        sl = _slack(s)
        if s.get("new"):
            st = "late" if _late(sl) else "new"
        else:
            b = base[i if i < k else i - 1]
            st = "base_late" if _late(b) else ("late" if _late(sl) else "ok")
        out.append({"no": i + 1, "name": s.get("name"), "lat": float(s["lat"]), "lng": float(s["lng"]),
                    "eta": min_to_hm(s["done"]), "target": min_to_hm(s.get("target")),
                    "slack": None if sl is None else round(sl, 1), "new": bool(s.get("new")), "state": st})
    return out


def _pt(s):
    return None if s is None else {"lat": s["lat"], "lng": s["lng"], "name": s.get("name")}


def _days_detail(res: list) -> list[dict]:
    """[P9-4b-1] 날짜별 판정 (화면 날짜 띠). kind = ok 지킴 · tight 지킴(여유 6분 미만) · new 새로 늦음.
    base_late = 신규 없이도 늦은 배송지 있던 날 · dep = 출발 추정(첫 완료 - 운전 - 머무름) · dep_dev = 기간 중앙 대비 분."""
    out, deps = [], []
    for p, i in res:
        st = p["stops"]
        dep = st[0]["done"] - (st[0].get("leg_min") or 0.0) - DWELL_MIN
        deps.append(dep)
        k = i["k"]
        blk = None
        if i["newly"]:
            for s in st[k:]:
                x = _slack(s)
                if x is not None and not _late(x) and _late(x - i["delta"]):
                    blk = s.get("name") or str(s.get("id"))
                    break
        elif _late(i["new_slack"]):
            blk = "신규 배송지"
        out.append({"day": p["day"], "wd": p.get("wd"),
                    "kind": "new" if i["fail"] else ("ok" if i["safe"] else "tight"),
                    "base_late": any(_late(_slack(s)) for s in st), "delta": round(i["delta"], 1),
                    "after": None if i["after_min"] is None else round(i["after_min"], 1),
                    "eta": min_to_hm(i["done"]), "dep": min_to_hm(dep), "_dep": dep, "k": k,
                    "prev": st[k - 1].get("name") if k > 0 else "출발지",
                    "next": st[k].get("name") if k < len(st) else None,
                    "blk": blk, "cover_by": p.get("cover_by")})
    dm = _q(deps, .5)
    for d in out:
        d["dep_dev"] = round(d.pop("_dep") - dm, 1) if dm is not None else None
    return sorted(out, key=lambda d: d["day"])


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
    # [P9-1g] 실패 원인 — 신규 늦음 / 뒤 배송지 늦어짐 + 막는 배송지 (조건부 사유·조정안 입력)
    f_new = f_down = 0
    blk: dict = {}
    for p, i in res:
        if not i["fail"]:
            continue
        if _late(i["new_slack"]):
            f_new += 1
        if i["newly"]:
            f_down += 1
            for st in p["stops"][i["k"]:]:
                x = _slack(st)
                if x is not None and not _late(x) and _late(x - i["delta"]):
                    nm = st.get("name") or str(st.get("id"))
                    blk[nm] = blk.get(nm, 0) + 1
    days = _days_detail(res)   # [P9-4b-1]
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
            "fail_new": f_new, "fail_down": f_down,
            "blockers": sorted(blk.items(), key=lambda x: (-x[1], x[0]))[:3],
            "days": days,
            "sample": {"day": p["day"], "k": k, "n_stops": len(p["stops"]), "delta": ins["delta"],
                       "new_slack": ins["new_slack"], "eta": min_to_hm(ins["done"]),
                       "prev": _pt(prev), "next": _pt(nxt), "route": route_seq(p, cand, ins)}}


def near_stats(plans: list[dict], cand: dict, own: set | None = None) -> dict:
    """[P9-3b] 가까운 노선 = 이 노선이 주 담당인 배송지 기준 (대신 방문 제외 — 테스트 지점 M: 이재일이 대신 간 공용1 배송지 372m).
    주 담당 배송지 없으면 2일 이상 간 곳, 그것도 없으면 전체 (near_basis = own · 2d · all).
    near_n = 1km 안 배송지 수 · near_v = 1km 안 방문 수(배송지 × 운행일) = 근접 동률 보조."""
    seen: dict = {}
    for p in plans:
        for s in p["stops"]:
            if s.get("new"):
                continue
            k = (round(s["lat"], 5), round(s["lng"], 5))
            v = seen.setdefault(k, {"days": set(), "name": s.get("name"), "own": False})
            v["days"].add(p["day"])
            if own and any(a in own for a in (s.get("aids") or [s.get("id")]) if a is not None):
                v["own"] = True
    items = list(seen.items())
    pool, basis = [x for x in items if x[1]["own"]], "own"
    if not pool:
        pool, basis = [x for x in items if len(x[1]["days"]) >= 2], "2d"
    if not pool:
        pool, basis = items, "all"
    if not pool:
        return {"near_m": None, "near_n": 0, "near_v": 0, "near_name": None, "near_basis": None}
    ds = [(straight_m(k[0], k[1], cand["lat"], cand["lng"]), v) for k, v in pool]
    m, v0 = min(ds, key=lambda x: x[0])
    inn = [v for d, v in ds if d <= NEAR_M]
    return {"near_m": m, "near_n": len(inn), "near_v": sum(len(v["days"]) for v in inn),
            "near_name": v0["name"], "near_basis": basis}


SUPPORT_SHARE = 0.5   # [P9-1c] 다른 노선이 주로 가는 배송지 방문이 절반 넘음 = 대신·임시 노선 (P8-b-2j-7: 최재경 99%·최정길 92%)


def main_owner(plans_by_mid: dict) -> dict:
    """[P9-3b] 배송지(aid)별 주 담당 = 가장 많은 날 간 노선 (동률이면 모두). support_mids · 가까운 노선 공용."""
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
    return main


def own_sets(plans_by_mid: dict) -> dict:
    """[P9-3b] 노선별 주 담당 배송지 집합 {mid: {aid}}."""
    out: dict = {}
    for a, ms in main_owner(plans_by_mid).items():
        for m in ms:
            out.setdefault(m, set()).add(a)
    return out


def support_mids(plans_by_mid: dict, share: float = SUPPORT_SHARE) -> set:
    """배송지별 주 담당 = 가장 많은 날 간 노선(동률이면 모두). 방문 중 주 담당이 아닌 곳이 share 초과 = 대신 노선."""
    main = main_owner(plans_by_mid)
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


# ---------- [P9-4a] 날 분류 — 대신 운행 날 = 원래 노선 · 섞임 날 = 판정 제외 (규칙: SIMULATION_RULES.md 14장) ----------
#   P9-4-0(12-02~12-29): 최재경 15일 = 자기 2 · 대신 10(조영진·윤재원·염슬기·최환영·이용희 미운행 날) · 섞임 3(토요일)
OWN_DAY, COVER_DAY = 0.6, 0.6


def classify_days(plans_by_mid: dict) -> dict:
    """{plan key: (own | cover | mixed, 대신한 노선, 자기 배송지 비율)}.
    own = 자기(주 담당) 배송지 60% 이상 / cover = 다른 한 노선 배송지 60% 이상 + 그 노선 그날 미운행 / 그 외 mixed."""
    main = main_owner(plans_by_mid)
    drove: dict = {}
    for mid, ps in plans_by_mid.items():
        for p in ps:
            drove.setdefault(p["day"], set()).add(mid)
    out = {}
    for mid, ps in plans_by_mid.items():
        for p in ps:
            c, n = {}, 0
            for st in p["stops"]:
                if st.get("new"):
                    continue
                aids = [a for a in (st.get("aids") or [st.get("id")]) if a is not None]
                if not aids:
                    continue
                n += 1
                ow = main.get(aids[0]) or set()
                if mid in ow:
                    c[mid] = c.get(mid, 0) + 1
                else:
                    for o in ow:
                        c[o] = c.get(o, 0) + 1 / len(ow)
            own = c.get(mid, 0) / n if n else 0.0
            oth = [(m, v) for m, v in c.items() if m != mid]
            dom, dv = max(oth, key=lambda x: (x[1], -x[0])) if oth else (None, 0.0)
            if own >= OWN_DAY:
                kd = "own"
            elif dom is not None and n and dv / n >= COVER_DAY and dom not in drove.get(p["day"], ()):
                kd = "cover"
            else:
                kd = "mixed"
            out[p["key"]] = (kd, dom, round(own, 3))
    return out


def regroup(plans_by_mid: dict, cls: dict) -> dict:
    """대신 운행 날 → 원래 노선 계획(cover_by = 실제 운전 노선), 섞임 날 → 뺌."""
    out: dict = {}
    for mid, ps in plans_by_mid.items():
        for p in ps:
            kd, dom, _ = cls.get(p["key"], ("own", None, 1.0))
            if kd == "own":
                out.setdefault(mid, []).append(p)
            elif kd == "cover":
                out.setdefault(dom, []).append({**p, "mid": dom, "key": f"{p['day']}:{dom}", "cover_by": mid})
    return {m: sorted(v, key=lambda p: p["day"]) for m, v in out.items() if v}


def _totals(cost_by_mid: dict) -> tuple:
    ok = [c for c in cost_by_mid.values() if c.get("cost_day") and c.get("rev_day")]
    return sum(c["cost_day"] for c in ok), sum(c["rev_day"] for c in ok)


def route_row(mid, plans, cand, cost_by_mid, names, n_days, sup, tot, own=None) -> dict | None:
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
            "few": len(plans) < FEW_SHARE * n_days, "support": mid in sup, **s, **near_stats(plans, cand, own),
            "add_cost": add_cost, "add_fuel": add_fuel, "ratio_before": rb, "ratio_after": ra,
            "d_ratio": (ra - rb) if ra is not None and rb is not None else None,
            "new_ratio": add_cost / new_rev if add_cost is not None and new_rev > 0 else None,
            "d_total": ((tc + add_cost) / (tr + new_rev) - tc / tr) if add_cost is not None and tr > 0 else None}


def route_rows(plans_by_mid: dict, cand: dict, cost_by_mid: dict, names: dict, n_days: int,
               support: set | None = None, extra: dict | None = None) -> list[dict]:
    sup = support_mids(plans_by_mid) if support is None else support
    tot = _totals(cost_by_mid)
    owns = own_sets(plans_by_mid)   # [P9-3b]
    rows = []
    for mid, plans in plans_by_mid.items():
        cc = dict(cand, extra=extra[mid]) if extra and mid in extra else cand   # [P9-4c]
        r = route_row(mid, plans, cc, cost_by_mid, names, n_days, sup, tot, owns.get(mid))
        if r is not None:
            r["real"] = extra.get(mid) if extra else None
            rows.append(r)
    return rows


def _nl(v):
    return (v is None, v if v is not None else 0)


# [P9-1d] 원거리 = 자주 가는 배송지 3km 밖 또는 추가 30분 초과 (P9-1c: 여의도 → 최환영 +55분이 지연 최소 1순위)
#   30분 = 하루 운전 중앙 161분(P9-0)의 약 19%. 원거리·운행 적음·대신 노선 = 기준별 순위 뒤 · 종합 제외
FAR_M, FAR_MIN = 3000, 30.0
SAME_ADDR_M = SAME_M   # [P9-4b-2] 자기 배송지 30m 안 = 동일 주소(같은 건물) → 그 노선 우선 (운행 적음·대신이어도 종합 후보)


def _bad(r) -> bool:
    """[P9-4a] 종합 제외 = 운행 적음 · 대신 · 주 담당 배송지 3km 밖. 추가 30분 초과(far_min)는 표시만 — 자르기는 조건 max_add."""
    return bool(r.get("few") or r.get("support") or r.get("far_m"))


def _order(rows, prim, sec, tol, grp=_bad):
    """순위 = 같은 묶음(_bad) 안에서 1위 값과 차이가 tol 이하면 같은 순위 (P9-1c: 32원 차이로 1·2·3위 갈림).
    prim None = 맨 뒤. 반환 (정렬 목록, {mid: 순위})."""
    def k(r):
        p = prim(r)
        return (grp(r), p is None, p if p is not None else 0, sec(r), r["mid"])
    order = sorted(rows, key=k)
    ranks, lead = {}, None
    for i, r in enumerate(order):
        p = prim(r)
        if (lead is not None and grp(r) == grp(lead[0]) and p is not None and lead[1] is not None
                and p - lead[1] <= tol):
            ranks[r["mid"]] = lead[2]
        else:
            lead = (r, p, i + 1)
            ranks[r["mid"]] = i + 1
    return order, ranks


def _neg(v):
    return None if v is None else -v


def _grp_near(r) -> bool:
    """[P9-3b] 가까운 노선 순위 = 거리만 — 추가 30분 초과(far_min)로 뒤로 밀지 않음 (테스트 지점 M: 공용6 1.4km가 5위였음)."""
    return bool((r.get("few") or r.get("support")) and not r.get("same_addr"))


# (키, 이름, 주 값(작을수록 좋음), 보조 값, 동률 폭)
CRITERIA = (
    ("near", "가장 가까운 노선", lambda r: r["near_m"], lambda r: -(r.get("near_v") or 0), 200.0, _grp_near),   # [P9-3b]
    ("delay", "지연 최소", lambda r: -(r.get("safe_share") or 0),   # [P9-1g] 안전 비율 우선 (P9-1f 역삼: 안전 58% 노선이 1순위)
     lambda r: (-r["ok_share"], r["late_med"] or 0, r["delta_med"]), 0.05),
    ("move", "이동 증가 최소", lambda r: r["delta_med"], lambda r: r["dkm_med"] or 0, 1.0),
    ("cost", "물류 효율", lambda r: r["add_cost"], lambda r: r["dkm_med"] or 0, 300.0),   # 추가 비용 = 전체 비율 변화와 같은 순위
    ("slack", "여유 최대", lambda r: _neg(r["after_med"]), lambda r: r["delta_med"], 5.0),
)


def pass_cond(r, cond) -> bool:
    """[P9-4a] 담당자 조건 (기본 꺼짐). min_ok = 지킨 날 비율 이상 · max_add = 추가 분 이하."""
    c = cond or {}
    if c.get("min_ok") is not None and r["ok_share"] < c["min_ok"]:
        return False
    if c.get("max_add") is not None and r["delta_med"] > c["max_add"]:
        return False
    return True


def cond_text(cond) -> str:
    c = cond or {}
    t = []
    if c.get("min_ok") is not None:
        t.append(f"지킨 날 {c['min_ok']:.0%} 이상")
    if c.get("max_add") is not None:
        t.append(f"추가 {c['max_add']:g}분 이하")
    return " · ".join(t) or "없음"


def _late_text(r) -> str:
    why = []
    if r.get("fail_down"):
        bn = ", ".join(n for n, _ in r.get("blockers") or [])
        why.append(f"뒤 배송지 늦어짐 {r['fail_down']}일" + (f" ({bn})" if bn else ""))
    if r.get("fail_new"):
        why.append(f"신규 늦음 {r['fail_new']}일")
    head = (f"늦는 날 {r['fail']}/{r['n']}일" if r.get("n") and r.get("fail") is not None
            else f"지킨 날 {r['ok_share']:.0%}")
    return head + (" — " + " · ".join(why) if why else "") + " (조정안 확인)"


def recommend(rows: list[dict], cond: dict | None = None) -> dict:
    """기준별 1·2순위 + 종합. [P9-4a] 지킨 날 기준선(80%)으로 노선을 빼지 않음 — 걸러내기는 담당자 조건(cond)만.
    ok          추천 = 운행 적음·대신·3km 밖 아님 + 조건 통과 중 순위 합 최소 · 늦는 날 0 · 안전 비율 TIGHT_SAFE 이상
    tight       추천은 있으나 늦는 날 있음 또는 안전 비율 낮음 → 조정안(출발 앞당김·옮기기·순서 바꾸기)
    conditional 조건을 통과한 노선 없음 → fallback = 조건 밖 순위 합 최소
    far         운행 적음·대신·3km 밖 노선만
    none        평가할 운행일 없음"""
    out = {"criteria": [], "overall": None, "reason": None, "fallback": None, "status": "none"}
    if not rows:
        out["reason"] = "평가할 운행일 없음 (요일·기간 확인)"
        return out
    for r in rows:
        r["far_m"] = r.get("near_m") is None or r["near_m"] > FAR_M   # [P9-3b] 주 담당 배송지 3km 밖
        r["far_min"] = r["delta_med"] > FAR_MIN                       # 추가 30분 초과 (표시만)
        r["far"] = r["far_m"] or r["far_min"]
        r["same_addr"] = bool(r.get("near_basis") == "own" and r.get("near_m") is not None
                              and r["near_m"] <= SAME_ADDR_M)   # [P9-4b-2]
    ranks: dict = {}
    for key, label, prim, sec, tol, *g in CRITERIA:
        order, rk = _order(rows, prim, sec, tol, *g)
        for mid, v in rk.items():
            ranks.setdefault(mid, {})[key] = v
        out["criteria"].append({"key": key, "label": label, "first": order[0]["mid"],
                                "second": order[1]["mid"] if len(order) > 1 else None, "tol": tol})
    for r in rows:
        r["ranks"] = ranks[r["mid"]]
        r["score"] = sum(r["ranks"].values())
        r["cond_ok"] = pass_cond(r, cond)
        r["eligible"] = r["cond_ok"] and (not _bad(r) or r["same_addr"])

    def best_of(pool):
        return min(pool, key=lambda r: (r["score"], -(r.get("safe_share") or 0), -r["ok_share"],
                                        r["delta_med"], r["mid"]))

    pool = [r for r in rows if r["eligible"]]
    same = [r for r in pool if r["same_addr"]]   # [P9-4b-2] 동일 주소 노선 우선
    out["same_addr"] = [r["mid"] for r in same]
    if same:
        pool = same
    if pool:
        best = best_of(pool)
        out["overall"] = best["mid"]
        ss = best.get("safe_share") or 0
        if best["ok_share"] < 1:
            out["status"], out["reason"] = "tight", _late_text(best)
        elif ss < TIGHT_SAFE:
            out["status"] = "tight"
            out["reason"] = f"추천 노선 안전 비율 {ss:.0%} — 남는 여유 {SAFE_MIN:g}분 미만인 날이 많음 (조정안 확인)"
        else:
            out["status"] = "ok"
        if same:
            tag = " · 운행 적음" if best.get("few") else (" · 대신 노선" if best.get("support") else "")
            head = f"동일 주소 배송지({best.get('near_name') or '-'} {best['near_m']:.0f}m) 담당 노선 우선{tag}"
            out["reason"] = head + (" — " + out["reason"] if out["reason"] else "")
        return out
    alt = [r for r in rows if not _bad(r)]
    if not alt:
        out["status"] = "far"
        out["reason"] = f"주 담당 배송지 {FAR_M // 1000}km 안인 담당 노선 없음 (3km 밖·대신·운행 적은 노선만 있음)"
        return out
    fb = best_of(alt)
    out["fallback"], out["status"] = fb["mid"], "conditional"
    out["reason"] = (f"조건({cond_text(cond)})을 만족하는 노선 없음 — 조건 밖 순위 합 최선 {fb.get('name', fb['mid'])} "
                     f"(지킨 날 {fb['ok_share']:.0%} · 추가 {fb['delta_med']:.1f}분)")
    return out

def _top(rows, n=3):
    """[P9-1f] 함께 배치 단계별 비교 (화면 설명용) — 종합과 같은 순서: 가능 → 점수 → 안전 → 지킨 비율 → 추가 시간."""
    o = sorted(rows, key=lambda r: (not r.get("eligible"), r.get("score", 999), -(r.get("safe_share") or 0),
                                    -r["ok_share"], r["delta_med"], r["mid"]))[:n]
    return [{"mid": r["mid"], "name": r["name"], "score": r.get("score"), "eligible": r.get("eligible"),
             "ok_share": r["ok_share"], "safe_share": r.get("safe_share"), "delta_med": r["delta_med"],
             "after_med": r.get("after_med")} for r in o]


def assign_all(plans_by_mid: dict, cands: list[dict], cost_by_mid: dict, names: dict, n_days: int,
               cond: dict | None = None) -> dict:
    """여러 곳 순차 배치. [P9-1d] 노선 선택 = 종합 추천(recommend)과 같은 규칙 (P9-1c: 역삼 개별 최환영 ↔ 함께 배치 염슬기).
    순서 = 손해(regret) 큰 곳부터: 다른 가능 노선의 최소 추가 시간 − 종합 노선 추가 시간 (다른 가능 노선 없으면 맨 먼저,
    가능 노선 자체가 없으면 맨 나중). 넣은 노선만 다시 계산."""
    plans = {m: list(ps) for m, ps in plans_by_mid.items()}
    sup = support_mids(plans_by_mid)
    tot = _totals(cost_by_mid)
    owns = own_sets(plans_by_mid)   # [P9-3b]
    memo: dict = {}
    left, steps = list(cands), []
    while left:
        pick = None
        for c in left:
            rows = []
            for mid, ps in plans.items():
                k = (id(c), mid)
                if k not in memo:
                    memo[k] = route_row(mid, ps, c, cost_by_mid, names, n_days, sup, tot, owns.get(mid))
                if memo[k] is not None:
                    rows.append(dict(memo[k]))
            if not rows:
                continue
            rec = recommend(rows, cond)   # [P9-4a]
            if rec["overall"] is not None:
                r = next(x for x in rows if x["mid"] == rec["overall"])
                others = [x["delta_med"] for x in rows if x["eligible"] and x["mid"] != r["mid"]]
                regret, ok = ((min(others) - r["delta_med"]) if others else float("inf")), True
            else:
                r = min(rows, key=lambda x: (_bad(x), -x["ok_share"], -(x.get("safe_share") or 0), x["delta_med"], x["mid"]))
                regret, ok = float("-inf"), False
            t = c.get("target")
            key = (-regret, t if t is not None else 10 ** 9, str(c.get("id")))
            if pick is None or key < pick[0]:
                pick = (key, c, r, ok, regret, rows, rec["status"])
        if pick is None:
            for c in left:
                steps.append({"id": c.get("id"), "name": c.get("name"), "mid": None, "route": None,
                              "reason": "평가할 운행일 없음", "order": len(steps) + 1})
            break
        _, c, r, ok, regret, rows_at, stt = pick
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
                      "regret": None if math.isinf(regret) else regret, "order": len(steps) + 1,
                      "top": _top(rows_at), "status": stt})   # [P9-1g]
        left = [x for x in left if x is not c]
    return {"steps": steps, "plans": plans}


def target_sens(plans_by_mid: dict, cand: dict, mids, times=SENS_TIMES) -> list[dict]:
    """[P9-1g] 신규 희망 시각 미입력 → 시각별 지킨·안전 비율 (P9-1g-0 여의도 공용4: 시각 없음 100% · 11:30 68%)."""
    out = []
    for mid in mids:
        if mid not in plans_by_mid:
            continue
        by = []
        for tm in times:
            s = summarize(plans_by_mid[mid], dict(cand, target=hm_to_min(tm)))
            by.append({"target": tm, "ok_share": s["ok_share"] if s else None,
                       "safe_share": s["safe_share"] if s else None})
        out.append({"mid": mid, "by": by})
    return out


# ---------- [P9-1h] 조정안 — tight·conditional일 때 자동 (규칙: SIMULATION_RULES.md 10장) ----------
ADJ_TOP = 3     # 막는 배송지 상위 몇 곳
ADJ_MAX = 3     # 조정안 최대 수


def _skey(st):
    return st.get("id") if st.get("id") is not None else st.get("name")


def remove_stop(plan: dict, key) -> tuple:
    """배송지 1곳 빼기 (원본 안 바꿈). 뒤 배송지 완료 시각 -= 절약 분.
    절약 = (실측 앞→뺀 곳→뒤 - 추정 앞→뒤 × 같은 배율) + 뺀 곳 머문 시간(최대 DWELL_MIN), 0 이상. 반환 (새 계획, 절약 분)."""
    stops = plan["stops"]
    idx = next((i for i, s in enumerate(stops) if _skey(s) == key), None)
    if idx is None:
        return plan, 0.0
    x = stops[idx]
    if idx == 0:
        p_lat, p_lng = plan["origin"][0], plan["origin"][1]
        p_done = x["done"] - x["leg_min"] - DWELL_MIN
    else:
        p = stops[idx - 1]
        p_lat, p_lng, p_done = p["lat"], p["lng"], p["done"]
    dw = max(0.0, min(DWELL_MIN, x["done"] - p_done - x["leg_min"]))
    new = list(stops[:idx])
    if idx + 1 < len(stops):
        n = stops[idx + 1]
        m1 = straight_m(p_lat, p_lng, x["lat"], x["lng"])
        m2 = straight_m(x["lat"], x["lng"], n["lat"], n["lng"])
        m0 = straight_m(p_lat, p_lng, n["lat"], n["lng"])
        f = _ratio(x["leg_min"] + n["leg_min"], drive_min(m1) + drive_min(m2))
        fk = _ratio((x.get("leg_km") or 0) + (n.get("leg_km") or 0), road_km(m1) + road_km(m2))
        leg0 = drive_min(m0) * f
        save = max(x["leg_min"] + n["leg_min"] - leg0, 0.0) + dw
        for i, s in enumerate(stops[idx + 1:]):
            s2 = dict(s)
            s2["done"] = s["done"] - save
            if i == 0:
                s2["leg_min"], s2["leg_km"] = leg0, road_km(m0) * fk
            new.append(s2)
    else:
        save = x["leg_min"] + dw
    return {**plan, "stops": new}, save


def _as_cand(st):
    return {"id": _skey(st), "name": st.get("name"), "lat": st["lat"], "lng": st["lng"],
            "target": st.get("target"), "dwell": None}


def _day_adjust(plan, cand, out_keys=(), back_keys=()):
    """하루: out_keys 빼기(다른 노선으로) · back_keys는 빼고 신규 넣은 뒤 같은 노선에 다시 넣기(순서 바꾸기)."""
    bk = set(back_keys)
    back = [_as_cand(s) for s in plan["stops"] if _skey(s) in bk]
    p, save = plan, 0.0
    for k in list(out_keys) + [b["id"] for b in back]:
        p, s = remove_stop(p, k)
        save += s
    ins = try_insert(p, cand)
    if ins is None:
        return None
    p = apply_insert(p, cand, ins)
    fail, safe, add = ins["fail"], ins["safe"], ins["delta"]
    for b in back:
        i2 = try_insert(p, b)
        p = apply_insert(p, b, i2)
        fail, safe, add = fail or i2["fail"], safe and i2["safe"], add + i2["delta"]
    return {"fail": fail, "safe": safe and not fail, "delta": add - save}


def _variant(plans, cand, out_keys=(), back_keys=()):
    wds = cand.get("weekdays")
    res = [r for r in (_day_adjust(p, cand, out_keys, back_keys) for p in plans
                       if not wds or p.get("wd") in wds) if r is not None]
    if not res:
        return None
    n = len(res)
    return {"n": n, "ok_share": sum(1 for r in res if not r["fail"]) / n,
            "safe_share": sum(1 for r in res if r["safe"]) / n, "delta_med": _q([r["delta"] for r in res], .5)}


def blockers_of(plans, cand, tight=False, n=ADJ_TOP) -> list[dict]:
    """신규를 넣으면 지연으로 바뀌는(tight면 여유 SAFE_MIN 미만으로 떨어지는) 기존 배송지 — 많은 날 순 상위 n."""
    wds = cand.get("weekdays")
    cnt, pts = {}, {}
    for p in plans:
        if wds and p.get("wd") not in wds:
            continue
        i = try_insert(p, cand)
        if i is None:
            continue
        for st in p["stops"][i["k"]:]:
            x = _slack(st)
            if x is None or _late(x):
                continue
            y = x - i["delta"]
            if (x >= SAFE_MIN and y < SAFE_MIN) if tight else _late(y):
                k = _skey(st)
                cnt[k] = cnt.get(k, 0) + 1
                pts.setdefault(k, []).append(st)
    out = []
    for k in sorted(cnt, key=lambda k: (-cnt[k], str(k)))[:n]:
        v = pts[k]
        tg = [s["target"] for s in v if s.get("target") is not None]
        out.append({"key": k, "name": v[0].get("name"), "days": cnt[k],
                    "lat": _q([s["lat"] for s in v], .5), "lng": _q([s["lng"] for s in v], .5),
                    "target": _q(tg, .5) if tg else None})
    return out


def _recv(others, combo, recv_mid, wds):
    """옮길 배송지를 받는 노선에 차례로 넣기 (같은 노선 2곳이면 앞 곳 넣은 계획에 다음 곳)."""
    cur, out = {}, []
    for b in combo:
        m = recv_mid[b["key"]]
        ps = cur.get(m, others[m])
        bc = {"id": b["key"], "name": b["name"], "lat": b["lat"], "lng": b["lng"], "target": b["target"],
              "dwell": None, "weekdays": wds}
        s = summarize(ps, bc)
        if s is None:
            return None
        out.append({"key": b["key"], "name": b["name"], "mid": m, "ok_share": s["ok_share"],
                    "safe_share": s["safe_share"], "delta_med": s["delta_med"]})
        nps = []
        for p in ps:
            if wds and p.get("wd") not in wds:
                nps.append(p)
                continue
            i = try_insert(p, bc)
            nps.append(apply_insert(p, bc, i) if i else p)
        cur[m] = nps
    return out


# [P9-4a] 출발 앞당김 — 그날 완료 시각 전체를 k분 당겨 다시 끼워 넣기 (P9-4-0 C: 공용1 5분 → 19/19)
ADV_MAX = 30
ADJ_RECV_OK = 0.8   # 옮기기 받는 노선은 지킨 날 80% 이상 유지 (다른 노선을 망치지 않기)


def _shift(plan, k):
    """[P9-4a-2] k분 앞당김. 원래 늦던 배송지는 희망 시각을 빼고 계산 — 앞당겨 제시간이 된 뒤 신규 때문에 다시 늦는 것을
    '새 지연'으로 세지 않음 (3장: 이미 지연이던 곳이 더 늦는 것은 실패 아님). P9-4a 검수: 공용1 4분 0.84 → 원래 늦은 5일 오판."""
    st = []
    for s in plan["stops"]:
        x = _slack(s)
        st.append(dict(s, done=s["done"] - k, target=None if (x is not None and _late(x)) else s.get("target")))
    return {**plan, "stops": st}


def advance_need(plans, cand, max_k=ADV_MAX) -> list:
    """날마다 지키려면 필요한 최소 앞당김 분 (0 = 지금도 지킴, None = max_k분으로도 안 됨)."""
    wds = cand.get("weekdays")
    out = []
    for p in plans:
        if wds and p.get("wd") not in wds:
            continue
        i = try_insert(p, cand)
        if i is None:
            continue
        if not i["fail"]:
            out.append(0)
            continue
        need = None
        for k in range(1, max_k + 1):
            j = try_insert(_shift(p, k), cand)
            if j is not None and not j["fail"]:
                need = k
                break
        out.append(need)
    return out


def advance_item(plans, cand, base, mid, names, cost_by_mid):
    need = advance_need(plans, cand)
    ks = [k for k in need if k]
    if not ks:
        return None
    K = max(ks)
    wds = cand.get("weekdays")
    res = [r for r in (try_insert(_shift(p, K), cand) for p in plans if not wds or p.get("wd") in wds) if r is not None]
    n = len(res)
    v = {"n": n, "ok_share": sum(1 for r in res if not r["fail"]) / n,
         "safe_share": sum(1 for r in res if r["safe"]) / n, "delta_med": _q([r["delta"] for r in res], .5)}
    if v["ok_share"] <= base["ok_share"]:
        return None
    cpm = (cost_by_mid.get(mid) or {}).get("cost_per_min")
    return {"kind": "advance", "mid": mid, "route": names.get(mid, str(mid)), "advance_min": K,
            "need": sorted(ks), "unsolved": sum(1 for k in need if k is None),
            "stops": [], "recv": [], "new": v, "safe_min": v["safe_share"], "net_min": v["delta_med"],
            "add_cost": v["delta_med"] * cpm if cpm is not None else None,
            "base": {"ok_share": base["ok_share"], "safe_share": base.get("safe_share"), "delta_med": base["delta_med"]}}


def adjust(plans_by_mid, cand, rows, rec, cost_by_mid, names, n_days, sup=None) -> dict:
    """[P9-1h] 조정안. 대상 노선 = 추천(tight) 또는 조건부 후보(conditional).
    move = 막는 배송지를 받는 노선(그 배송지의 종합 추천)으로 / reorder = 같은 노선 안에서 다시 넣기."""
    out = {"items": [], "note": None, "blockers": []}
    st = rec.get("status")
    if st not in ("tight", "conditional"):
        return out
    m = rec.get("overall") or rec.get("fallback")
    base = next((r for r in rows if r["mid"] == m), None)
    if base is None or m not in plans_by_mid:
        return out
    late_mode = (base.get("fail") or 0) > 0 or base["ok_share"] < 1   # [P9-4a] 늦는 날 있으면 지연 막는 곳, 아니면 여유 막는 곳
    adv = advance_item(plans_by_mid[m], cand, base, m, names, cost_by_mid)
    bls = blockers_of(plans_by_mid[m], cand, tight=not late_mode)
    if not bls:
        out["items"] = [adv] if adv else []
        out["note"] = "막는 기존 배송지 없음 (신규 자체 시간 조건·거리 문제)" + (" — 출발 앞당김안 참고" if adv else " — 전체 최적화 검토")
        return out
    sup = support_mids(plans_by_mid) if sup is None else sup
    others = {k: v for k, v in plans_by_mid.items() if k != m}
    wds = cand.get("weekdays") or []
    recv_mid = {}
    for b in bls:
        bc = {"id": b["key"], "name": b["name"], "lat": b["lat"], "lng": b["lng"], "target": b["target"],
              "dwell": None, "daily_revenue": 0, "weekdays": wds}
        recv_mid[b["key"]] = recommend(route_rows(others, bc, cost_by_mid, names, n_days, sup))["overall"]
    out["blockers"] = [{"key": b["key"], "name": b["name"], "days": b["days"], "target": min_to_hm(b["target"]),
                        "recv": recv_mid[b["key"]], "lat": b["lat"], "lng": b["lng"]} for b in bls]

    def cpm(mid):
        return (cost_by_mid.get(mid) or {}).get("cost_per_min")

    combos = [(b,) for b in bls] + [(a, c) for i, a in enumerate(bls) for c in bls[i + 1:]]
    props = []
    for combo in combos:
        keys = [b["key"] for b in combo]
        if all(recv_mid[k] is not None for k in keys):
            v = _variant(plans_by_mid[m], cand, out_keys=keys)
            rv = _recv(others, combo, recv_mid, wds) if v else None
            if v and rv is not None:
                props.append(("move", combo, v, rv))
        v = _variant(plans_by_mid[m], cand, back_keys=keys)
        if v:
            props.append(("reorder", combo, v, []))
    items = []
    for kind, combo, v, rv in props:
        safe = min([v["safe_share"]] + [x["safe_share"] for x in rv])
        better = v["ok_share"] > base["ok_share"] or (v["ok_share"] == base["ok_share"]
                                                     and safe > (base.get("safe_share") or 0))   # [P9-4a] 지금보다 나아짐
        if not better or not all(x["ok_share"] >= ADJ_RECV_OK for x in rv):
            continue
        cost = None
        if cpm(m) is not None and all(cpm(x["mid"]) is not None for x in rv):
            cost = v["delta_med"] * cpm(m) + sum(x["delta_med"] * cpm(x["mid"]) for x in rv)
        for x in rv:
            x["route"] = names.get(x["mid"], str(x["mid"]))
        items.append({"kind": kind, "mid": m, "route": names.get(m, str(m)),
                      "stops": [{"key": b["key"], "name": b["name"], "days": b["days"],
                                 "target": min_to_hm(b["target"]), "lat": b["lat"], "lng": b["lng"]} for b in combo],
                      "new": v, "recv": rv, "safe_min": safe,
                      "net_min": v["delta_med"] + sum(x["delta_med"] for x in rv), "add_cost": cost,
                      "base": {"ok_share": base["ok_share"], "safe_share": base.get("safe_share"),
                               "delta_med": base["delta_med"]}})
    items = drop_dominated(items)   # [P9-2]
    items.sort(key=lambda x: (len(x["stops"]), -x["safe_min"], x["net_min"], x["kind"]))
    if not items:   # [P9-4a] 원인 문구 (P9-4-0 C: 받을 노선 없음을 '80% 미만'으로 잘못 안내)
        no_recv = all(recv_mid[b["key"]] is None for b in bls)
        out["note"] = (f"막는 배송지 {len(bls)}곳: " + ("받을 수 있는 다른 노선 없음 · " if no_recv else "")
                       + "옮기기·순서 바꾸기로 나아지지 않음" + (" — 출발 앞당김안 참고" if adv else " — 전체 최적화 검토"))
    out["items"] = ([adv] if adv else []) + items[:ADJ_MAX]
    return out


def drop_dominated(items: list) -> list:
    """[P9-2] 조정안 정리 — 더 적은 배송지(부분 집합)로 지킨 날·최저 안전이 같거나 높고 순 추가 시간이 같거나 적은 안이 있으면 뺌.
    P9-1h 여의도: 유밤+새담 순서 바꾸기(지킴 84% · 안전 21% · 13.7분)는 유밤만(84% · 42% · 7.4분)보다 모두 못함."""
    def ks(x):
        return {str(s["key"]) for s in x["stops"]}
    out = []
    for x in items:
        if any(y is not x and len(y["stops"]) < len(x["stops"]) and ks(y) <= ks(x)
               and y["new"]["ok_share"] >= x["new"]["ok_share"] and y["safe_min"] >= x["safe_min"]
               and y["net_min"] <= x["net_min"] for y in items):
            continue
        out.append(x)
    return out


# ---------- [P9-3] NAVER 길찾기 확인 — 대표 날 끼워 넣기 위치(앞→신규→뒤)를 실제 경로로 (규칙: SIMULATION_RULES.md 11장) ----------
VERIFY_ROUTES = 3   # 확인 노선 최대 (추천·조건부 + 기준별 1순위)


def _vpoint(p, ins):
    stops, k = p["stops"], ins["k"]
    if k == 0:
        prev = {"lat": p["origin"][0], "lng": p["origin"][1], "name": "출발",
                "done": stops[0]["done"] - stops[0]["leg_min"] - DWELL_MIN}
    else:
        s = stops[k - 1]
        prev = {"lat": s["lat"], "lng": s["lng"], "name": s.get("name"), "done": s["done"]}
    nxt = None
    if k < len(stops):
        s = stops[k]
        nxt = {"lat": s["lat"], "lng": s["lng"], "name": s.get("name"), "leg_min": s["leg_min"], "leg_km": s.get("leg_km")}
    return {"key": p["key"], "day": p["day"], "mid": p["mid"], "k": k, "prev": prev, "next": nxt,
            "est_delta": ins["delta"], "est_fail": ins["fail"], "est_after": ins.get("after_min")}


def verify_days(plans: list, cand: dict, n: int = 2) -> list[dict]:
    """대표 날 = 추가 시간 중앙인 날 + 남는 여유가 가장 적은 날 (같으면 1일)."""
    wds = cand.get("weekdays")
    res = []
    for p in plans:
        if wds and p.get("wd") not in wds:
            continue
        i = try_insert(p, cand)
        if i is not None:
            res.append((p, i))
    if not res:
        return []
    srt = sorted(res, key=lambda x: (x[1]["delta"], x[0]["day"]))
    pick = [srt[len(srt) // 2]]
    tight = [x for x in res if x[1].get("after_min") is not None]
    if tight:
        pick.append(min(tight, key=lambda x: (x[1]["after_min"], x[0]["day"])))
    out, seen = [], set()
    for p, i in pick[:n]:
        if p["key"] not in seen:
            seen.add(p["key"])
            out.append(_vpoint(p, i))
    return out


TF_LO, TF_HI = 0.5, 1.5
TF_MIN_BASE = 5.0   # [P9-3c] 지금 앞→뒤 5분 미만 = 잡음 큼 (12-11 2.4분 → ×0.55) → 이번 확인 중앙 배수


def time_factor(stored, now_min) -> float:
    """[P9-3b] 시각 보정 = 저장 실측 앞→뒤(배송 시각) ÷ 지금 NAVER 앞→뒤(호출 시각), 0.5~1.5.
    12-30 15시 점검: 청담안느→애니컴 저장 13.1분(12-05 08:16) · 지금 20.3분 · 거리 6.57≈6.56km."""
    if not stored or not now_min:
        return 1.0
    return min(max(stored / now_min, TF_LO), TF_HI)


def verify_eval(plan: dict, cand: dict, vp: dict, a1: float, a2=None, km1=None, km2=None, f: float = 1.0) -> dict:
    """실제 추가 = (NAVER 앞→신규 + 신규→뒤) × 시각 보정 f − 저장 실측 앞→뒤 + 머무는 시간 → 같은 규칙으로 시간 조건 다시 판정."""
    a1 = a1 * f
    a2 = None if a2 is None else a2 * f
    dw = DWELL_MIN if cand.get("dwell") is None else float(cand["dwell"])
    nx = vp["next"]
    if nx is None:
        drive, dkm = a1, km1
    else:
        drive = max(a1 + (a2 or 0.0) - nx["leg_min"], 0.0)
        dkm = (None if km1 is None or km2 is None or nx.get("leg_km") is None
               else max(km1 + km2 - nx["leg_km"], 0.0))
    delta = drive + dw
    tgt = cand.get("target")
    new_slack = None if tgt is None else tgt - (vp["prev"]["done"] + a1 + dw)
    newly, after = [], []
    for s in plan["stops"][vp["k"]:]:
        x = _slack(s)
        if x is None or _late(x):
            continue
        after.append(x - delta)
        if _late(x - delta):
            newly.append(s.get("name") or str(s.get("id")))
    if new_slack is not None:
        after.append(new_slack)
    fail = bool(newly) or _late(new_slack)
    am = min(after) if after else None
    return {"delta": delta, "dkm": dkm, "fail": fail, "newly": newly[:3], "new_slack": new_slack,
            "after_min": am, "safe": (not fail) and (am is None or am >= SAFE_MIN)}
