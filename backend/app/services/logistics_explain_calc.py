"""[P8-0b-9] 물류비 산출 상세 — 순수 함수 (DB 없음, 단위 테스트 대상)."""
from __future__ import annotations

from statistics import median

OIL = ("gasoline", "diesel", "lpg")
LABOR_KIND = {"actual": "근무 기록", "monthly": "월급 (영업일 분할)", "missing": "기록 없음 → 계약 시간 예상"}
RATIO_RULE = ("보정 참고 = 경로 기준 × 배율. 배율 = 최근 마감 달의 차량·월별 (주유 기록 ÷ 경로 기준) 연료별 중앙값. "
              "경로 기준은 배송 구간(route_legs)만 세므로 복귀·출퇴근·주유/충전 이동·실주행 연비 차이가 배율에 담김. "
              "전기차 배율 = 외부 충전 기록이 있는 전기차만 (회사 충전분은 기록이 없어 표본에서 빠짐). 어느 합계에도 넣지 않음")
# (키, 이름, 구분, 산출식, 원천)
FLOW = (
    ("labor", "인건비", "확정", "근무 기록 시간 × 시급 · 월급 = 월급 ÷ 그달 영업일 (오늘까지)", "근무 기록 · 인력 계약"),
    ("labor_est", "인건비 예상", "예상", "근무 기록 없는 날 = 계약 시간 기준 · 오늘 이후 월급 몫", "인력 계약"),
    ("ot_expected", "연장 예상", "예상", "근무표 기준 연장 예상 수당", "근무 기록 · 인력 계약"),
    ("incentive", "인센티브", "확정", "인센티브·수당 화면 집계 그대로", "인센티브·수당"),
    ("extras", "특수 수당", "확정", "인센티브·수당 화면 특수 수당 그대로", "인센티브·수당"),
    ("vat", "부가세", "확정", "부가세 적용 계약 인력의 금액 기준 10%", "인력 계약"),
    ("vehicle", "차량비", "확정", "기간 비용 ÷ 영업일 + 지출 → 그날 그 차로 운행한 계정 균분 (운행 없는 날 몫 = 같은 달 운행일로)", "차량·지출"),
    ("fuel", "유류비 (마감)", "확정", "그달 주유 기록 → 차량별 경로 거리 비중으로 날짜 배분 → 그날 운행 계정 균분", "차량·지출 › 유류비"),
    ("fuel_est", "유류비 (마감 전 입력)", "예상", "지금까지 입력한 주유 기록 (월 마감 후 확정)", "차량·지출 › 유류비"),
)


def fuel_group(ft) -> str | None:
    return "ev" if ft == "ev" else ("oil" if ft in OIL else None)


def ratio_samples(rec: dict, base: dict, ftype: dict, closed: set) -> dict:
    """rec·base = {(차량, 연, 월): 원}. 마감 달 · 기록>0 · 경로 기준>0만 표본. 반환 {연료군: {ratio, n, vehicles, samples}}."""
    groups: dict = {}
    for (vid, y, m), r in sorted(rec.items()):
        b = int(base.get((vid, y, m)) or 0)
        g = fuel_group(ftype.get(vid))
        if (y, m) not in closed or int(r or 0) <= 0 or b <= 0 or g is None:
            continue
        groups.setdefault(g, []).append({"vehicle_id": vid, "month": f"{y}-{m:02d}", "rec": int(r), "base": b,
                                         "ratio": round(int(r) / b, 2)})
    return {g: {"ratio": round(median(x["ratio"] for x in s), 2), "n": len(s),
                "vehicles": len({x["vehicle_id"] for x in s}), "samples": s} for g, s in groups.items()}


def adj(amount, ratio):
    return round(int(amount or 0) * ratio) if ratio else None


def labor_rows(cells: list, names: dict, today_iso: str) -> list:
    """cost_view(cells_out=True) cells → 인력별 인건비 (cost_view와 같은 확정/예상 판정)."""
    rows: dict = {}
    for c in cells:
        d = str(c["date"])[:10]
        acc = c.get("manager_name") or "계정 미지정"
        for w in c.get("workers") or []:
            wid = int(w["worker_id"])
            r = rows.get(wid)
            if r is None:
                r = rows[wid] = {"worker_id": wid, "name": names.get(wid) or f"인력 {wid}", "actual": 0, "est": 0, "ot": 0,
                                 "days": 0, "missing": 0, "ride_along": 0, "vat_applied": False, "accounts": {}, "items": []}
            kind, amt, ot = w.get("kind"), int(w.get("labor") or 0), int(w.get("ot") or 0)
            actual = kind == "actual" or (kind == "monthly" and d <= today_iso)
            r["actual" if actual else "est"] += amt
            r["ot"] += ot
            r["days"] += 1
            r["missing"] += int(kind == "missing")
            r["ride_along"] += int(bool(w.get("ride_along")))
            r["vat_applied"] = r["vat_applied"] or bool(w.get("vat_applied"))
            r["accounts"][acc] = r["accounts"].get(acc, 0) + amt
            r["items"].append({"date": d, "account": acc, "kind": LABOR_KIND.get(kind, kind), "state": "확정" if actual else "예상",
                               "clock_in": w.get("clock_in"), "clock_out": w.get("clock_out"), "end_mode": w.get("end_mode"),
                               "labor": amt, "ot": ot, "ride_along": bool(w.get("ride_along"))})
    out = []
    for r in rows.values():
        r["accounts"] = [{"account": k, "amount": v} for k, v in sorted(r["accounts"].items(), key=lambda kv: -kv[1])]
        r["items"].sort(key=lambda x: x["date"])
        out.append(r)
    return sorted(out, key=lambda r: -(r["actual"] + r["est"]))
# END logistics_explain_calc.py
