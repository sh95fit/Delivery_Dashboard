"""[P8-a-10] 통합 배송 건 (같은 주소 묶음) — 순수 함수 (DB 없음, 단위 테스트 대상). 화면 용어 = terms.tsx 6장.

- 통합 배송 건 = 같은 날 · 같은 노선 · 같은 식사에 도로명 주소가 같은 배송 건 묶음 = 1건 (층·부서만 다른 배송지)
  · 주소 정리: 괄호 내용 제거 · 공백 정리 · 시도 약칭. 도로명 없으면 좌표(소수 4자리 ≈ 10m), 그것도 없으면 배송지 id
  · 취소 건은 묶지 않음. 노선이 다르면 실제 두 번 간 것이라 따로 셈
- 순위 '배송 건' = 실제로 간 횟수(정수). 비용 합계는 그대로
- 공유 주소 = 서로 다른 고객사가 한 주소를 씀 → 각 고객사에 실제 횟수로 표시, 직접비·운영 공통비 몫은 식수 비중으로
  다시 나눔(차액만 옮김 → 합계 불변). 단가 분모 unit_n = 식수 비중 환산 건수 → 같은 주소 고객사 = 같은 단가
"""
from __future__ import annotations

import re

from app.services.analysis_calc import NO_KEY, _iso, _key, _meal_ok, ratio
from app.services.cost_alloc_calc import split_int
from app.services.sales_calc import region_label

_PAREN = re.compile(r"\([^)]*\)")
_SP = re.compile(r"\s+")
SIDO_SHORT = {"서울특별시": "서울", "경기도": "경기", "인천광역시": "인천"}
DAY_LIMIT = 31


def norm_street(s) -> str:
    t = _SP.sub(" ", _PAREN.sub(" ", str(s or ""))).strip()
    if not t:
        return ""
    p = t.split(" ")
    p[0] = SIDO_SHORT.get(p[0], p[0])
    return " ".join(p)


def place_key(street, lat, lng, address_id) -> str:
    s = norm_street(street)
    if s:
        return "st:" + s
    if lat is not None and lng is not None:
        return f"geo:{float(lat):.4f},{float(lng):.4f}"
    return f"id:{address_id}"


def annotate(rows: list[dict], streets: dict) -> list[dict]:
    for r in rows:
        aid = r.get("address_id")
        st = streets.get(int(aid)) if aid is not None else None
        r["place"] = place_key(st, r.get("lat"), r.get("lng"), aid)
        r["street"] = norm_street(st) or (r.get("address_name") or "-")
    return rows


def groups_of(rows: list[dict], meal: str) -> list[list[dict]]:
    g: dict = {}
    for r in rows:
        if not _meal_ok(r.get("meal"), meal):
            continue
        if r.get("cancelled"):
            k = ("x", _iso(r["work_date"]), r.get("stop_key"))
        else:
            k = (_iso(r["work_date"]), _key(r.get("manager_key")), r.get("meal"), bool(r.get("is_internal")), r["place"])
        g.setdefault(k, []).append(r)
    return list(g.values())


def reduction(groups, by, internal: bool = True) -> tuple[dict, dict]:
    """({기준: 줄어든 건수}, {기준: 묶인 원 건수}). internal=False = 직원식 제외 (고객사·권역 순위 규칙)."""
    red: dict = {}
    mer: dict = {}
    for g in groups:
        if len(g) < 2 or (not internal and g[0].get("is_internal")):
            continue
        k = by(g[0])
        red[k] = red.get(k, 0) + len(g) - 1
        mer[k] = mer.get(k, 0) + len(g)
    return red, mer


def ops_ratio(alloc: list[dict], shares: list[dict]) -> dict:
    """(날짜, 노선, 식사) → 운영 공통비 몫 / 직접비 (배송 건 줄 기준)."""
    d: dict = {}
    o: dict = {}
    for x, sh in zip(alloc, shares):
        if x.get("row_kind") != "stop":
            continue
        k = (_iso(x["work_date"]), _key(x.get("manager_key")), x.get("meal"))
        d[k] = d.get(k, 0) + int(x.get("cost_total") or 0)
        o[k] = o.get(k, 0) + sum(sh.values())
    return {k: (o[k] / d[k] if d[k] else 0.0) for k in d}


def _new_place(r0: dict) -> dict:
    return {"place": r0["place"], "street": r0["street"], "visits": 0, "equiv": 0.0, "raw": 0, "merged": 0,
            "shared": 0, "days": set(), "direct": 0, "ops": 0, "members": {}, "partners": {}, "day_rows": []}


def _add_members(pl: dict, live: list[dict]) -> None:
    for r in live:
        mk = r.get("address_id") if r.get("address_id") is not None else r.get("stop_key")
        m = pl["members"].setdefault(mk, {"name": r.get("address_name") or "-", "acc": _key(r.get("account_id")),
                                          "n": 0, "meals": 0, "direct": 0})
        m["n"] += 1
        m["meals"] += int(r.get("meals") or 0)
        m["direct"] += int(r.get("cost_total") or 0)


def account_view(groups, ratio_of: dict) -> tuple[dict, dict]:
    acc: dict = {}
    places: dict = {}
    for g in groups:
        live = [r for r in g if not r.get("is_internal")]
        if not live:
            continue
        parts: dict = {}
        for r in live:
            p = parts.setdefault(_key(r.get("account_id")), {"meals": 0, "n": 0, "direct": 0})
            p["meals"] += int(r.get("meals") or 0)
            p["n"] += 1
            p["direct"] += int(r.get("cost_total") or 0)
        keys = sorted(parts)
        w = [parts[k]["meals"] for k in keys]
        if not sum(w):
            w = [parts[k]["n"] for k in keys]
        tot = sum(w)
        shared, merged = len(keys) > 1, len(live) > 1
        gdirect = sum(parts[k]["direct"] for k in keys)
        newd = [parts[k]["direct"] for k in keys]
        dops = [0] * len(keys)
        r0 = live[0]
        rt = ratio_of.get((_iso(r0["work_date"]), _key(r0.get("manager_key")), r0.get("meal")), 0.0)
        est = [round(parts[k]["direct"] * rt) for k in keys]   # [P8-a-10c] 운영 공통비 몫 = 직접비 × 그날 노선·식사 비율
        newo = list(est)
        if shared:
            newd = split_int(gdirect, w)
            newo = split_int(sum(est), w)
            dops = [a - b for a, b in zip(newo, est)]
        day = _iso(r0["work_date"])
        names = [r.get("address_name") or "-" for r in live]
        for i, k in enumerate(keys):
            a = acc.setdefault(k, {"visits": 0, "equiv": 0.0, "raw": 0, "merged": 0, "shared": 0, "d_direct": 0, "d_ops": 0})
            a["visits"] += 1
            a["equiv"] += w[i] / tot
            a["raw"] += parts[k]["n"]
            a["merged"] += int(merged)
            a["shared"] += int(shared)
            a["d_direct"] += newd[i] - parts[k]["direct"]
            a["d_ops"] += dops[i]
            pl = places.setdefault((k, r0["place"]), _new_place(r0))
            pl["visits"] += 1
            pl["equiv"] += w[i] / tot
            pl["raw"] += parts[k]["n"]
            pl["merged"] += int(merged)
            pl["shared"] += int(shared)
            pl["days"].add(day)
            pl["direct"] += newd[i]
            pl["ops"] += newo[i]
            _add_members(pl, live)
            if shared:
                for j, kk in enumerate(keys):
                    pl["partners"][kk] = pl["partners"].get(kk, 0) + w[j]
            pl["day_rows"].append({"date": day, "meal": r0.get("meal"), "manager": r0.get("manager_name"),
                                   "names": names, "n": len(live), "group_direct": gdirect, "direct": newd[i],
                                   "share": round(w[i] / tot * 100) if shared else None})
    return acc, places


def region_places(groups, ratio_of=None) -> dict:
    out: dict = {}
    for g in groups:
        live = [r for r in g if not r.get("is_internal")]
        if not live:
            continue
        r0 = live[0]
        pl = out.setdefault(region_label(r0), {}).setdefault(r0["place"], _new_place(r0))
        pl["visits"] += 1
        pl["equiv"] += 1
        pl["raw"] += len(live)
        pl["merged"] += int(len(live) > 1)
        pl["shared"] += int(len({_key(r.get("account_id")) for r in live}) > 1)
        pl["days"].add(_iso(r0["work_date"]))
        pl["direct"] += sum(int(r.get("cost_total") or 0) for r in live)
        rt = (ratio_of or {}).get((_iso(r0["work_date"]), _key(r0.get("manager_key")), r0.get("meal")), 0.0)
        pl["ops"] += sum(round(int(r.get("cost_total") or 0) * rt) for r in live)
        _add_members(pl, live)
    return out


def place_revenue(stops: list[dict], streets: dict) -> tuple[dict, dict]:
    """매출 배송 건(직원식 제외) → ({(고객사, 주소): 순매출}, {주소: 순매출})."""
    by_acc: dict = {}
    by_place: dict = {}
    for s in stops:
        if s.get("is_internal"):
            continue
        aid = s.get("address_id")
        st = streets.get(int(aid)) if aid is not None else None
        p = place_key(st, s.get("lat"), s.get("lng"), aid)
        v = int(s.get("net_revenue") or 0)
        k = (_key(s.get("account_id")), p)
        by_acc[k] = by_acc.get(k, 0) + v
        by_place[p] = by_place.get(p, 0) + v
    return by_acc, by_place


def _acc_name(names: dict, k) -> str:
    return names.get(k) or ("고객사 미연결" if k == NO_KEY else f"고객사 {k}")


def refresh(r: dict) -> dict:
    """건수·비용이 바뀐 순위 행의 파생 값. 단가 분모 = unit_n (없으면 배송 건)."""
    n, net = (r.get("unit_n") or r["stops"]), r["net_revenue"]
    cost = r["direct"] + r["ops"] + r.get("exc", 0)
    r.update(cost=cost, contribution=net - cost, cost_rate=ratio(cost, net),
             contribution_direct=net - r["direct"], cost_rate_direct=ratio(r["direct"], net),
             unit_total=round(cost / n) if n else None, unit_direct=round(r["direct"] / n) if n else None)
    return r


def _place_out(p: dict, rev: int, names: dict, own=None) -> dict:
    eq = round(p["equiv"], 3)
    mem = sorted(p["members"].values(), key=lambda m: (m["acc"] != own, -m["n"], m["name"]))
    ptot = sum(p["partners"].values())
    partners = [{"account": _acc_name(names, k), "own": k == own, "pct": round(v / ptot * 100, 1)}
                for k, v in sorted(p["partners"].items(), key=lambda x: (-x[1], x[0]))] if ptot else []
    accs = sorted({m["acc"] for m in mem})
    if partners:
        how = "공유 주소: " + " · ".join(f"{x['account']}{' (이 고객사)' if x['own'] else ''} {x['pct']}%"
                                         for x in partners) + " — 식수 비중으로 나눔"
    elif len(accs) > 1:
        how = "여러 고객사가 같은 주소: " + " · ".join(_acc_name(names, k) for k in accs)
    elif len(mem) > 1:
        how = f"같은 고객사 배송지 {len(mem)}곳(층)을 같은 주소로 묶음"
    else:
        how = None
    days = sorted(p["day_rows"], key=lambda d: (d["date"], d["meal"] or ""))
    return {"place": p["place"], "street": p["street"], "visits": p["visits"], "equiv": eq, "raw": p["raw"],
            "merged": p["merged"], "shared": p["shared"], "days": len(p["days"]), "net_revenue": rev,
            "direct": p["direct"], "ops": p["ops"], "unit_direct": round(p["direct"] / p["visits"]) if p["visits"] else None,
            "unit_full": round((p["direct"] + p["ops"]) / p["visits"]) if p["visits"] else None, "how": how,
            "members": [{"name": m["name"], "account": _acc_name(names, m["acc"]), "own": m["acc"] == own,
                         "n": m["n"], "meals": m["meals"], "direct": m["direct"]} for m in mem],
            "partners": partners, "day_rows": days[:DAY_LIMIT], "day_total": len(days)}


def card_stops(cards: dict, groups) -> dict:
    red, _ = reduction(groups, lambda r: 0)
    n = red.get(0, 0)
    raw = cards.get("stops") or 0
    if not n or not raw:
        return cards
    s = raw - n
    cost, exc, d = cards["cost"], cards.get("exc") or 0, cards["direct"]
    cards.update(stops_raw=raw, stops=s, unit_total=round(cost / s) if s else None,
                 unit_normal=round((cost - exc) / s) if s else None, unit_direct=round(d / s) if s else None)
    return cards


def _fit_ops(ps: list[dict], total: int) -> None:
    """[P8-a-10c] 주소별 운영 공통비 합 = 순위 행 운영 공통비 (원 단위 나머지 → 직접비 큰 주소)."""
    if not ps:
        return
    diff = int(total) - sum(p["ops"] for p in ps)
    if diff:
        big = max(ps, key=lambda p: (p["direct"], p["street"]))
        big["ops"] += diff
        e = big["visits"]   # [P8-a-12] 단가 분모 = 실제 방문 횟수
        big["unit_full"] = round((big["direct"] + big["ops"]) / e) if e else None


def _reduce_row(r: dict, red: int, mer: int) -> None:
    r["raw_stops"] = r["stops"]
    r["stops"] = r["stops"] - red
    r["unit_n"] = r["stops"]
    r["merged"] = mer
    refresh(r)


def apply_rows(dim: str, rows: list[dict], groups, ratio_of: dict, revenue, names_of) -> list[dict]:
    by_acc_rev, by_place_rev = revenue
    if dim == "manager":
        red, mer = reduction(groups, lambda r: _key(r.get("manager_key")))
        for r in rows:
            _reduce_row(r, red.get(r["key"], 0), mer.get(r["key"], 0))
        return rows
    if dim == "region":
        red, mer = reduction(groups, region_label, internal=False)
        rp = region_places(groups, ratio_of)
        names = names_of({m["acc"] for d in rp.values() for p in d.values() for m in p["members"].values()})
        for r in rows:
            _reduce_row(r, red.get(r["name"], 0), mer.get(r["name"], 0))
            ps = [_place_out(p, by_place_rev.get(p["place"], 0), names) for p in rp.get(r["name"], {}).values()]
            r["places"] = sorted(ps, key=lambda p: (-p["net_revenue"], p["street"]))
            _fit_ops(r["places"], r["ops"])
        return rows
    av, pls = account_view(groups, ratio_of)
    per: dict = {}
    for (k, _), pl in pls.items():
        per.setdefault(k, []).append(pl)
    names = names_of({m["acc"] for pl in pls.values() for m in pl["members"].values()} | {k for (k, _) in pls})
    for r in rows:
        a = av.get(r["key"])
        r.update(raw_stops=r["stops"], unit_n=r["stops"], equiv_n=r["stops"], merged=0, shared=0, adj=0, places=[])
        if not a:
            continue
        r["stops"] = a["visits"]
        r["equiv_n"] = round(a["equiv"], 3)   # [P8-a-12] 중복 없는 방문 수 (합계 줄 분모)
        r["unit_n"] = a["visits"]   # [P8-a-12] 단가 분모 = 실제 방문 횟수 (비용만 식수 비중) ·   # [P8-a-10c] 반올림은 화면 표시에서만
        r["merged"], r["shared"] = a["merged"], a["shared"]
        r["direct"] += a["d_direct"]
        r["ops"] += a["d_ops"]
        r["adj"] = a["d_direct"] + a["d_ops"]
        ps = [_place_out(p, by_acc_rev.get((r["key"], p["place"]), 0), names, own=r["key"]) for p in per.get(r["key"], [])]
        r["places"] = sorted(ps, key=lambda p: (-p["net_revenue"], p["street"]))
        _fit_ops(r["places"], r["ops"])
        refresh(r)
    return rows
