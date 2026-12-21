"""[P8-a-20] 매출·비용 분석 산출 상세 — 순수 함수 (DB 없음). 금액은 분석 화면 계산 그대로, 설명·검산만."""
from __future__ import annotations

from app.services import analysis_calc as ac

TIME_COLS = ("labor", "labor_est", "ot_expected", "extras", "vat")
GROUP_ORDER = {"direct": 0, "ops": 1, "exc": 2}
OFF_LABEL = {"annual": "연차·휴가", "sick": "병가", "personal": "개인 사정", "factory": "공장 휴무",
             "holiday": "공휴일", "other": "기타"}   # [P8-a-24] frontend api/worklogs OFF_REASONS와 같게


def _i(v) -> int:
    return int(v or 0)


def kind_of(r: dict) -> str:
    return "direct" if r.get("row_kind") == "stop" else (r.get("extra_kind") or "etc")


def matrix(rows: list[dict]) -> list[dict]:
    """fact_cost_stop 종류별 합 -> 시간 인건비(예상 포함)·차량·유류·인센티브·합·구성차(0이어야 함)."""
    out = []
    for r in rows:
        k = kind_of(r)
        t = sum(_i(r.get(c)) for c in TIME_COLS)
        v, f, inc = _i(r.get("vehicle")), _i(r.get("fuel")) + _i(r.get("fuel_est")), _i(r.get("incentive"))
        c = _i(r.get("cost_total"))
        out.append({"kind": k, "label": "배송 직접비" if k == "direct" else ac.EXTRA_LABEL.get(k, k),
                    "group": "direct" if k == "direct" else ac.group_of(k), "n": _i(r.get("n")),
                    "time": t, "est": _i(r.get("labor_est")) + _i(r.get("ot_expected")),
                    "vehicle": v, "fuel": f, "incentive": inc, "cost": c, "gap": c - (t + v + f + inc)})
    return sorted(out, key=lambda x: (GROUP_ORDER[x["group"]], -x["cost"]))


def moved(mat: list[dict], alloc: list[dict]) -> dict:
    """공통비 상한(cap_ops)으로 ops_over에 옮긴 금액 (원래 종류별) = 저장 합 - 분석 계산 후 합."""
    after: dict = {}
    for r in alloc:
        if r.get("row_kind") != "stop" and r.get("extra_kind") != "ops_over":
            k = r.get("orig_kind") or r.get("extra_kind") or "etc"   # [P8-a-21] 재분류 전 종류 기준
            after[k] = after.get(k, 0) + _i(r.get("cost_total"))
    return {m["kind"]: m["cost"] - after.get(m["kind"], 0) for m in mat
            if m["group"] == "ops" and m["cost"] != after.get(m["kind"], 0)}


def cap_list(alloc: list[dict], names: dict | None = None, cap: float = ac.OPS_CAP) -> list[dict]:
    """상한에 걸린 날·노선: 직접비, 상한(직접비×cap), 원래 공통비, 남긴 공통비, 옮긴 금액."""
    names = names or {}
    g: dict = {}
    for r in alloc:
        e = g.setdefault((ac._iso(r["work_date"]), ac._key(r.get("manager_key"))), {"direct": 0, "ops": 0, "over": 0})
        c = _i(r.get("cost_total"))
        if r.get("row_kind") == "stop":
            e["direct"] += c
        elif r.get("extra_kind") == "ops_over":
            e["over"] += c
        elif ac.group_of(r.get("extra_kind")) == "ops":
            e["ops"] += c
    out = [{"date": d, "key": k, "name": names.get(k) or ("계정 없음" if k == ac.NO_KEY else f"계정 {k}"),
            "direct": e["direct"], "limit": int(e["direct"] * cap), "ops_before": e["ops"] + e["over"],
            "kept": e["ops"], "over": e["over"]} for (d, k), e in g.items() if e["over"]]
    return sorted(out, key=lambda x: (x["date"], x["key"]))


def month_gaps(rows: list[dict]) -> list[dict]:
    """월별 입력 상태 경고. rows: month, stop_n, prep_n, after_n, labor_est, ot_expected, incentive, cost_total."""
    out, ref = [], None
    for r in sorted(rows, key=lambda x: x["month"]):
        m, n, cost = r["month"], _i(r.get("stop_n")), _i(r.get("cost_total"))
        est, inc = _i(r.get("labor_est")) + _i(r.get("ot_expected")), _i(r.get("incentive"))
        if est:
            out.append({"month": m, "level": "warn", "kind": "labor_est", "amount": est, "pct": ac.ratio(est, cost),
                        "msg": f"{m} 예상 인건비 {est:,}원({ac.ratio(est, cost)}%) — 근무 기록 미입력일은 계약 시간으로 계산 (물류비에 포함)"})
        if n and not _i(r.get("prep_n")) and not _i(r.get("after_n")):
            out.append({"month": m, "level": "warn", "kind": "unmeasured", "amount": 0, "pct": None,
                        "msg": f"{m} 출근 후 출발 준비·복귀 후 퇴근까지 0건 — 출퇴근 시각이 없어 측정 안 됨. "
                               "그 시간 인건비가 다른 종류(배송 직접비 등)에 들어가 직접비 비중↑·공통비↓ (합계는 같음)"})
        if n and not inc and ref:
            approx = round(ref[0] / ref[1] * n) if ref[1] else 0
            out.append({"month": m, "level": "warn", "kind": "incentive", "amount": approx, "pct": None,
                        "msg": f"{m} 인센티브 0원 — 일자별 입력 전이면 물류비가 작게 나옴 "
                               f"(참고: {ref[2]} 배송 건당 인센티브 기준 약 {approx:,}원 · 합계 미포함)"})
        if inc and n:
            ref = (inc, n, m)
    return out


def checks(mat: list[dict], mv: dict, cs: dict, day_total: int, shift: int = 0) -> list[dict]:
    """shift = [P8-a-21] 예외 비용 -> 운영 공통비로 재분류한 금액."""
    s = lambda g: sum(m["cost"] for m in mat if m["group"] == g)  # noqa: E731
    over, total = sum(mv.values()), sum(m["cost"] for m in mat)
    items = [("배송 직접비 = 카드 직접비", s("direct"), cs["direct"]),
             ("공통비(저장) − 상한 이동 + 재분류 = 카드 공통비", s("ops") - over + shift, cs["ops"]),
             ("예외(저장) + 상한 이동 − 재분류 = 카드 예외 비용", s("exc") + over - shift, cs["exc"]),
             ("배분 합계 = 물류비(일 합계)", total, day_total),
             ("구성 합 = 줄 합계", total - sum(m["gap"] for m in mat), total)]
    return [{"name": n, "left": a, "right": b, "diff": a - b} for n, a, b in items]


def reclassed(alloc: list[dict]) -> list[dict]:
    """[P8-a-21] 재분류 내역: 원래 종류 -> 분석 종류, 건수·날짜 수·금액. shift = 예외↔공통비 그룹이 바뀜."""
    g: dict = {}
    for r in alloc:
        o, t = r.get("orig_kind"), r.get("extra_kind")
        if not o or t == "ops_over":
            continue
        why = r.get("vac_why")   # [P8-a-21c]
        off = r.get("vac_off") if why == "off" else None   # [P8-a-24]
        bk = bool(r.get("vac_backup")) if t == "vacancy_paid" else False   # [P8-a-24b] 그날 백업 배송 발생
        if t == "vacancy_paid":   # [P8-a-24b] 배송 없음 → 휴무 지정 = 유급 휴무 · 없으면 결원 · 백업 배송 여부
            tl = ((f"유급 휴무 · {OFF_LABEL.get(off, off)}" if off else ac.EXTRA_LABEL.get(t, t))
                  + (" · 백업 대체 배송" if bk else " · 대체 배송 없음"))
        else:
            tl = ac.EXTRA_LABEL.get(t, t)
        e = g.setdefault((o, t, why, off, bk), {"from": o, "from_label": ac.EXTRA_LABEL.get(o, o), "to": t,
                                  "to_label": tl, "shift": ac.group_of(o) != ac.group_of(t),
                                  "n": 0, "days": set(), "cost": 0})
        e["n"] += _i(r.get("n"))
        e["days"].add(ac._iso(r["work_date"]))
        e["cost"] += _i(r.get("cost_total"))
    return [{**e, "days": len(e["days"])} for e in sorted(g.values(), key=lambda x: -x["cost"])]
