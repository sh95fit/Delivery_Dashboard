"""[P8-0b-2b] 비용 배분 — 순수 함수 (DB 없음, 단위 테스트 대상). 기준 = ROADMAP.md 2장.

계정×일 비용(fact_cost_day 칸 + cost_view 인력별 내역)을 배송 건 줄과 부가 포인트 줄로 나눈다.
- 시간 묶음(인건비·예상·연장·추가 비용·부가세) = 배송 건 + 노선 진입 + 시간형 부가 포인트
- 차량비 = 배송 건 + 노선 진입 + 복귀 + 장시간 공백 / 유류비 = NAVER 거리 / 인센티브 = 취소 아닌 배송 건 균등
- 합계는 원 단위까지 같다 (항목마다 최대 나머지 방식)
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from statistics import median

from app.services.cost_facts_calc import COST_KEYS, NO_MANAGER
from app.services.route_return_calc import at_origin, new_block, point_key

KST = timezone(timedelta(hours=9))
VERSION = "p8-0b-6"   # [P8-0b-6] 유류비 추정 fuel_proxy = 거리 비중
TIME_KEYS = ("labor", "labor_est", "ot_expected", "extras", "vat")
VEH_KEYS = ("vehicle",)
DIST_KEYS = ("fuel", "fuel_est", "fuel_proxy")
COUNT_KEYS = ("incentive",)
TIME_EXTRAS = ("prep", "wait", "return", "after_return", "long_gap", "off_route")
VEH_EXTRAS = ("return", "long_gap")
EXTRA_KINDS = TIME_EXTRAS + ("after_off", "ride_along", "no_delivery", "unassigned")

CLUSTER_M = 100                 # 인근 묶음 = 직전 배송지와 NAVER 거리 100m 이하 · 같은 좌표 · 같은 구간
BATCH_MS = 30_000               # 묶음 안 30초 이내 완료 = 묶음 일괄 완료
DOUBT_MS = 60_000               # 완료 간격 − 운전 < 1분 = 완료 시각 의심
DETOUR_FLAG_MS = 10 * 60_000    # 특이 시간 10분 이상 = 경유·정체 가능
LONG_GAP_MS = 30 * 60_000       # 특이 시간 30분 초과분 = 부가 포인트 장시간 공백
PRIOR_N = 5
DEFAULT_DWELL_MIN = 3.8
DEFAULT_MS = int(DEFAULT_DWELL_MIN * 60_000)
DEFAULT_DETOUR = 1.3
MEAL_BUCKETS = ((10, "01-09"), (20, "10-19"), (30, "20-29"), (50, "30-49"))
VAT_RATE = 0.1
MONTHLY_DAY_MS = 8 * 60 * 60_000   # [P8-0b-2d] 월급제(출퇴근 기록 없음) 기준 근무 8시간


# ---------------------------------------------------------------- 기본 도구
def split_int(total: int, weights: list) -> list[int]:
    """정수 total을 가중치대로 나눔 (최대 나머지, 합 = total). 가중치 합 0 = 균등."""
    n = len(weights)
    if n == 0:
        return []
    w = [max(int(round(float(x) * 1000)), 0) for x in weights]
    s = sum(w)
    if s == 0:
        w, s = [1] * n, n
    sign, t = (-1 if total < 0 else 1), abs(int(total))
    base = [t * x // s for x in w]
    rem = [t * x % s for x in w]
    for i in sorted(range(n), key=lambda i: (-rem[i], i))[: t - sum(base)]:
        base[i] += 1
    return [sign * b for b in base]


def _share(total: float, weights: list) -> list[float]:
    s = sum(weights)
    if not weights:
        return []
    if s <= 0:
        return [total / len(weights)] * len(weights)
    return [total * x / s for x in weights]


def straight_m(a_lat, a_lng, b_lat, b_lng) -> float:
    p1, p2 = math.radians(float(a_lat)), math.radians(float(b_lat))
    dp, dl = p2 - p1, math.radians(float(b_lng) - float(a_lng))
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def _ms(v) -> int | None:
    if v is None:
        return None
    if isinstance(v, str):
        v = datetime.fromisoformat(v)
    if v.tzinfo is None:
        v = v.replace(tzinfo=KST)
    return int(v.timestamp() * 1000)


def _clock_ms(d: date, hm) -> int | None:
    if not hm:
        return None
    h, m = (int(x) for x in str(hm)[:5].split(":"))
    return int(datetime(d.year, d.month, d.day, h, m, tzinfo=KST).timestamp() * 1000)


def _common(vals):
    c = Counter(v for v in vals if v)
    return c.most_common(1)[0][0] if c else None


# ---------------------------------------------------------------- 처리 시간 추정
def meal_bucket(meals) -> str:
    m = int(meals or 0)
    for hi, label in MEAL_BUCKETS:
        if m < hi:
            return label
    return "50+"


def dwell_est_ms(meals, stat, bucket_med: dict) -> int:
    """(n × 배송지 중앙값 + 5 × 식수 구간 중앙값) ÷ (n + 5). stat = (배송지 중앙값 분, 관측 수) | None."""
    b = float(bucket_med.get(meal_bucket(meals)) or DEFAULT_DWELL_MIN)
    if stat and int(stat[1] or 0) > 0:
        n, m = int(stat[1]), float(stat[0])
        b = (n * m + PRIOR_N * b) / (n + PRIOR_N)
    return int(round(b * 60_000))


# ---------------------------------------------------------------- 회차 · 묶음 · 출발 구간
def split_blocks(legs: list[dict], origin: dict, d=None) -> list[list[dict]]:
    """회차 = 출발지에서 시작하는 구간마다 새로 (중식·석식). 2026-11-29 이전은 석식 추정 분리 포함."""
    blocks: list[list[dict]] = []
    prev = None
    for lg in sorted(legs, key=lambda x: int(x["seq"])):
        if not blocks or new_block(prev, lg, origin, d):
            blocks.append([])
        blocks[-1].append(lg)
        prev = lg
    return blocks


def legacy_entry(block: list[dict], origin: dict, returns: dict) -> list[dict]:
    """석식 추정 분리 회차 첫 구간 = 출발지 → 첫 지점 (그 지점 복귀 경로 역방향 근사, 없으면 원래 구간)."""
    b0 = dict(block[0])
    b0["_legacy"] = True
    rt = returns.get(point_key(b0["to_lat"], b0["to_lng"]))
    if rt and rt.get("status") != "unreachable":
        b0.update(from_lat=origin["lat"], from_lng=origin["lng"],
                  duration_ms=int(rt.get("duration_ms") or 0), distance_m=int(rt.get("distance_m") or 0))
    return [b0] + list(block[1:])


def clusters_of(block: list[dict]) -> list[int]:
    out, cid = [], -1
    for i, lg in enumerate(block):
        near = i > 0 and (lg.get("status") == "same" or int(lg.get("distance_m") or 0) <= CLUSTER_M)
        if not near:
            cid += 1
        out.append(cid)
    return out


def surrogate(block: list[dict], cl: list[int]) -> tuple[int, int, bool]:
    """첫 묶음 자기 몫 (운전 ms, 거리 m, 적용 여부) = 묶음 밖 최근접 배송지 직선거리 × 우회 계수 ÷ 노선 속도."""
    first = block[0]
    dur0, dist0 = int(first.get("duration_ms") or 0), int(first.get("distance_m") or 0)
    inner = [lg for lg, c in zip(block, cl) if c == 0]
    outer = [lg for lg, c in zip(block, cl) if c > 0]
    if not outer or dur0 <= 0:
        return dur0, dist0, False
    nn = min(straight_m(a["to_lat"], a["to_lng"], b["to_lat"], b["to_lng"]) for a in inner for b in outer)
    ratios, dsum, tsum = [], 0, 0
    for lg in block[1:]:
        if (lg.get("status") or "ok") != "ok":
            continue
        dm, tm = int(lg.get("distance_m") or 0), int(lg.get("duration_ms") or 0)
        st = straight_m(lg["from_lat"], lg["from_lng"], lg["to_lat"], lg["to_lng"])
        if st > 50 and dm > 0:
            ratios.append(dm / st)
        if dm > 0 and tm > 0:
            dsum, tsum = dsum + dm, tsum + tm
    detour = median(ratios) if ratios else DEFAULT_DETOUR
    speed = dsum / tsum if tsum else (dist0 / dur0 if dur0 else 0)
    sd = min(nn * detour, dist0)
    sm = min(int(round(sd / speed)) if speed > 0 else dur0, dur0)
    return sm, int(round(sd)), True


# ---------------------------------------------------------------- 줄
def _row(d, mk, kind, extra_kind=None, **kw) -> dict:
    r = {"work_date": d, "manager_key": mk, "row_kind": kind, "extra_kind": extra_kind,
         "stop_key": None, "prev_stop_key": None, "ref_stop_key": None, "cluster_id": None, "cluster_size": None,
         "account_id": None, "address_id": None, "meal": None, "is_internal": False,
         "drive_ms": 0.0, "dwell_ms": 0.0, "extra_ms": 0.0, "entry_ms": 0.0, "dist_m": 0.0, "entry_m": 0.0,
         "flags": set()}
    r.update(kw)
    return r


def _stop_row(d, mk, s) -> dict:
    return _row(d, mk, "stop", stop_key=str(s["stop_key"]), account_id=s.get("account_id"),
                address_id=s.get("address_id"), meal=s.get("meal"), is_internal=bool(s.get("is_internal")))


def _finish(rows: list[dict]) -> list[dict]:
    for i, r in enumerate(rows, 1):
        r["line_no"] = i
        for k in COST_KEYS:
            r[k] = int(r.get(k) or 0)
        r["cost_total"] = sum(r[k] for k in COST_KEYS)
        for k in ("drive_ms", "dwell_ms", "extra_ms", "entry_ms", "dist_m", "entry_m"):
            r[k] = int(round(r[k] or 0))
        r["flags"] = sorted(r["flags"])
    return rows


def check(rows: list[dict], cell: dict) -> dict:
    """줄 합 − 계정×일 비용. 빈 dict = 정상."""
    out = {}
    for k in COST_KEYS:
        diff = sum(int(r[k]) for r in rows) - int(cell.get(k) or 0)
        if diff:
            out[k] = diff
    return out


# ---------------------------------------------------------------- 배분
def allocate(d: date, mk: int, cell: dict, stops: list[dict], legs: list[dict], origin: dict,
             returns: dict, est: dict) -> list[dict]:
    """d·계정 하나. stops = 그날 배송 건(stop_key, account_id, address_id, meal, is_internal, cancelled),
    legs = route_legs 행, returns = {point_key: {status, distance_m, duration_ms}}, est = {stop_key: 처리 추정 ms}."""
    amounts = {k: int(cell.get(k) or 0) for k in COST_KEYS}
    if mk == NO_MANAGER:
        r = _row(d, mk, "extra", "unassigned")
        r.update(amounts)
        return _finish([r])

    workers = cell.get("workers") or []
    fixed: list[dict] = []
    ride = {k: 0 for k in COST_KEYS}
    for w in workers:
        if not w.get("ride_along"):
            continue
        lab = int(w.get("labor") or 0)
        ride["labor" if w.get("kind") in ("actual", "monthly") else "labor_est"] += lab
        ride["ot_expected"] += int(w.get("ot") or 0)
        if w.get("vat_applied"):
            ride["vat"] += int(round(lab * VAT_RATE))
    ride = {k: min(v, max(amounts[k], 0)) for k, v in ride.items()}
    if any(ride.values()):
        r = _row(d, mk, "extra", "ride_along")
        r.update(ride)
        fixed.append(r)
        amounts = {k: amounts[k] - ride[k] for k in COST_KEYS}

    cancelled = []
    for s in stops:
        if s.get("cancelled"):
            r = _stop_row(d, mk, s)
            r["flags"].add("cancelled")
            cancelled.append(r)
    live = [s for s in stops if not s.get("cancelled")]
    if not live:
        r = _row(d, mk, "extra", "no_delivery")
        r.update(amounts)
        return _finish(fixed + cancelled + [r])

    rows = {str(s["stop_key"]): _stop_row(d, mk, s) for s in live}
    order = list(rows)
    estv = lambda k: int(est.get(k) or DEFAULT_MS)       # noqa: E731
    extras: list[dict] = []
    seen: set[str] = set()
    w0 = [w for w in workers if not w.get("ride_along")]
    end_mode = "last_stop" if w0 and all(w.get("end_mode") == "last_stop" for w in w0) else "return"
    ins = [m for m in (_clock_ms(d, w.get("clock_in")) for w in w0) if m is not None]
    outs = [m for m in (_clock_ms(d, w.get("clock_out")) for w in w0) if m is not None]
    blocks = split_blocks(legs, origin, d) if legs else []
    blocks = [legacy_entry(b, origin, returns)
              if bi > 0 and not at_origin(b[0]["from_lat"], b[0]["from_lng"], origin) else b
              for bi, b in enumerate(blocks)]

    spans, last_keys, cno = [], [], 0
    for bi, block in enumerate(blocks):
        cl = clusters_of(block)
        keys_of = [[str(k) for k in (lg.get("to_stop_ids") or []) if str(k) in rows] for lg in block]
        for ks in keys_of:
            seen.update(ks)
        if block[0].get("_legacy"):
            for ks in keys_of:
                for k in ks:
                    rows[k]["flags"].add("dinner_split")
        sm, sd, sur = surrogate(block, cl)
        dur0, dist0 = int(block[0].get("duration_ms") or 0), int(block[0].get("distance_m") or 0)
        # 묶음: 들어오는 운전·거리 + 묶음 안 이동 = 구성원 균등
        for c in sorted(set(cl)):
            idx = [i for i, x in enumerate(cl) if x == c]
            ks = [k for i in idx for k in keys_of[i]]
            if not ks:
                continue
            drv = sum(int(block[i].get("duration_ms") or 0) for i in idx)
            dst = sum(int(block[i].get("distance_m") or 0) for i in idx)
            if c == 0:
                drv, dst = drv + sm - dur0, dst + sd - dist0
            for k in ks:
                r = rows[k]
                r["drive_ms"] += drv / len(ks)
                r["dist_m"] += dst / len(ks)
                r["cluster_id"], r["cluster_size"] = cno, len(ks)
                if c == 0 and sur:
                    r["flags"].add("first_surrogate")
            cno += 1
        # 처리 · 특이 시간 (구간별)
        n = len(block)
        dwell, extra = [0.0] * n, [0.0] * n
        for i, lg in enumerate(block):
            ks = keys_of[i]
            e = sum(estv(k) for k in ks)
            dwell[i] = e
            if i == 0:
                continue
            pk = keys_of[i - 1]
            for k in ks:
                rows[k]["prev_stop_key"] = pk[0] if pk else None
            at, prev = _ms(lg.get("delivered_at")), _ms(block[i - 1].get("delivered_at"))
            if at is None or prev is None:
                for k in ks:
                    rows[k]["flags"].add("estimated")
                continue
            gap = at - prev
            res = gap - int(lg.get("duration_ms") or 0)
            if cl[i] == cl[i - 1] and gap < BATCH_MS:
                for k in ks:
                    rows[k]["flags"].add("batch_complete")
                carry, j = e, i - 1          # 처리 시간이 앞 배송지 간격에 이미 들어 있음
                while carry > 0 and j >= 0 and cl[j] == cl[i]:
                    take = min(extra[j], carry)
                    extra[j], carry, j = extra[j] - take, carry - take, j - 1
            elif res < DOUBT_MS:
                for k in ks:
                    rows[k]["flags"].add("completion_doubt")
            else:
                dwell[i] = min(e, res)
                extra[i] = res - dwell[i]
        for i in range(n):
            ks = keys_of[i]
            if not ks:
                continue
            x = extra[i]
            if x > LONG_GAP_MS:
                k0 = ks[0]
                extras.append(_row(d, mk, "extra", "long_gap", extra_ms=x - LONG_GAP_MS, ref_stop_key=k0,
                                   cluster_id=rows[k0]["cluster_id"], meal=rows[k0]["meal"]))
                x = LONG_GAP_MS
                for k in ks:
                    rows[k]["flags"].add("long_gap")
            if x >= DETOUR_FLAG_MS:
                for k in ks:
                    rows[k]["flags"].add("detour_maybe")
            e = sum(estv(k) for k in ks)
            for k in ks:
                rows[k]["dwell_ms"] += dwell[i] * (estv(k) / e if e else 1 / len(ks))
                rows[k]["extra_ms"] += x / len(ks)
        # 회차 시작(역산 출발) · 끝(복귀 도착 또는 직퇴)
        bkeys = [k for ks in keys_of for k in ks]
        first_at, last_at = _ms(block[0].get("delivered_at")), _ms(block[-1].get("delivered_at"))
        start = first_at - dur0 if first_at is not None else None
        end = last_at
        if not (bi == len(blocks) - 1 and end_mode == "last_stop"):
            rt = returns.get(point_key(block[-1]["to_lat"], block[-1]["to_lng"]))
            rr = _row(d, mk, "extra", "return", meal=_common(rows[k]["meal"] for k in bkeys),
                      ref_stop_key=bkeys[-1] if bkeys else None)
            if rt and rt.get("status") != "unreachable":
                rr["extra_ms"], rr["dist_m"] = int(rt.get("duration_ms") or 0), int(rt.get("distance_m") or 0)
            else:
                rr["flags"].add("return_missing")
            extras.append(rr)
            if end is not None:
                end += rr["extra_ms"]
        spans.append((start, last_at, end))
        last_keys = bkeys
        # 노선 진입 = 출발 구간 − 첫 묶음 자기 몫 → 회차 배송 건에 비중대로
        ent_ms, ent_m = dur0 - sm, dist0 - sd
        if bkeys and (ent_ms > 0 or ent_m > 0):
            tw = [rows[k]["drive_ms"] + rows[k]["dwell_ms"] + rows[k]["extra_ms"] for k in bkeys]
            dw = [rows[k]["dist_m"] for k in bkeys]
            for k, a, b in zip(bkeys, _share(ent_ms, tw), _share(ent_m, dw)):
                rows[k]["entry_ms"] += a
                rows[k]["entry_m"] += b

    # 대기 · 출발 전 · 복귀 후 / 퇴근 후
    for (_, _, e0), (s1, _, _) in zip(spans, spans[1:]):
        if e0 is not None and s1 is not None and s1 > e0:
            extras.append(_row(d, mk, "extra", "wait", extra_ms=s1 - e0))
    if spans:
        first_start = spans[0][0]
        if ins and first_start is not None and first_start > min(ins):
            extras.append(_row(d, mk, "extra", "prep", extra_ms=first_start - min(ins)))
        _, last_at, last_end = spans[-1]
        if outs:
            co = max(outs)
            if end_mode == "last_stop":
                if last_at is not None and co > last_at:
                    extras.append(_row(d, mk, "extra", "after_off", extra_ms=co - last_at))
            elif last_end is not None and co > last_end:
                extras.append(_row(d, mk, "extra", "after_return", extra_ms=co - last_end))
            if last_at is not None and co < last_at:
                for k in last_keys:
                    rows[k]["flags"].add("record_mismatch")

    # 경로·완료 기록 없는 배송 건 = 노선 처리 시간 중앙값
    no_route = not blocks
    med = median([estv(k) for k in order])
    for k in order:
        if k not in seen:
            rows[k]["dwell_ms"] = med
            rows[k]["flags"].add("no_route" if no_route else "estimated")

    # [P8-0b-2d] 월급제 · 출퇴근 기록 없음 = 기준 근무 중 운행으로 설명 안 되는 시간 → 배송 외 근무
    if not ins and not outs and any(w.get("kind") == "monthly" for w in w0):
        if spans and spans[0][0] is not None and spans[-1][2] is not None:
            busy = spans[-1][2] - spans[0][0]
        else:
            busy = (sum(rows[k]["drive_ms"] + rows[k]["dwell_ms"] + rows[k]["extra_ms"] for k in order)
                    + sum(r["extra_ms"] for r in extras))
        if MONTHLY_DAY_MS > busy:
            extras.append(_row(d, mk, "extra", "off_route", extra_ms=MONTHLY_DAY_MS - busy))

    srows = [rows[k] for k in order]
    allr = srows + extras
    eq = [1] * len(srows) + [0] * len(extras)
    if no_route:
        tw = vw = dw = eq
        if extras:
            tw = [r["dwell_ms"] for r in srows] + [r["extra_ms"] if r["extra_kind"] in TIME_EXTRAS else 0
                                                   for r in extras]
    else:
        sw = [r["drive_ms"] + r["dwell_ms"] + r["extra_ms"] + r["entry_ms"] for r in srows]
        tw = sw + [r["extra_ms"] if r["extra_kind"] in TIME_EXTRAS else 0 for r in extras]
        vw = sw + [r["extra_ms"] if r["extra_kind"] in VEH_EXTRAS else 0 for r in extras]
        dw = [r["dist_m"] + r["entry_m"] for r in srows] + [r["dist_m"] if r["extra_kind"] == "return" else 0
                                                             for r in extras]
        tw = tw if sum(tw) > 0 else eq
        vw = vw if sum(vw) > 0 else eq
        dw = dw if sum(dw) > 0 else vw
    for keys, w in ((TIME_KEYS, tw), (VEH_KEYS, vw), (DIST_KEYS, dw), (COUNT_KEYS, eq)):
        for k in keys:
            for r, v in zip(allr, split_int(amounts[k], w)):
                r[k] = v
    return _finish(fixed + allr + cancelled)
