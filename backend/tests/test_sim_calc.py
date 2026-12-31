"""[P9-1] 시뮬레이션 순수 함수 — 끼워 넣기·시간 조건·기준별 순위·여러 곳 순차 배치."""
from app.services import sim_calc as sc


def _plan(mid, stops, day="2026-11-02", wd=0, origin=(37.50, 127.00)):
    return {"key": f"{day}:{mid}", "day": day, "wd": wd, "mid": mid, "origin": origin,
            "stops": [dict(s, new=False, aids=[s["id"]], name=s.get("name", "x")) for s in stops]}


def _near(target_b=None):
    return _plan(1, [
        {"id": 1, "lat": 37.50, "lng": 127.01, "done": 600.0, "target": None, "leg_min": 5.0, "leg_km": 1.2},
        {"id": 2, "lat": 37.50, "lng": 127.03, "done": 620.0, "target": target_b, "leg_min": 10.0, "leg_km": 2.5},
    ])


def _far():
    return _plan(2, [
        {"id": 3, "lat": 37.60, "lng": 127.20, "done": 600.0, "target": None, "leg_min": 20.0, "leg_km": 15.0},
        {"id": 4, "lat": 37.61, "lng": 127.21, "done": 610.0, "target": None, "leg_min": 3.0, "leg_km": 1.5},
    ], origin=(37.57, 127.07))


C = {"id": "c1", "name": "신규", "lat": 37.50, "lng": 127.02, "target": None}


def test_drive_min_bands():
    assert sc.drive_min(10) == 0
    assert abs(sc.drive_min(200) - 2.596) < 1e-6
    assert abs(sc.drive_min(1000) - 6.33) < 1e-6
    assert sc.road_km(10) == 0
    assert abs(sc.road_km(1000) - 1.47) < 1e-6


def test_hm():
    assert sc.hm_to_min("11:30") == 690
    assert sc.hm_to_min("9:05") == 545
    assert sc.hm_to_min("11:30:00") == 690
    assert sc.hm_to_min(None) is None and sc.hm_to_min("abc") is None
    assert sc.min_to_hm(545) == "09:05"


def test_insert_between_nearest():
    ins = sc.try_insert(_near(), C)
    assert ins["k"] == 1
    assert 5 < ins["delta"] < 8
    assert not ins["fail"] and ins["safe"]


def test_insert_avoids_new_late():
    ins = sc.try_insert(_near(target_b=623.0), C)
    assert ins["k"] == 2 and not ins["fail"]


def test_insert_all_fail_least_late():
    ins = sc.try_insert(_near(target_b=623.0), dict(C, target=625.0))
    assert ins["fail"] and ins["k"] == 1


def test_apply_insert_shifts_downstream():
    p = _near()
    ins = sc.try_insert(p, C)
    q = sc.apply_insert(p, C, ins)
    assert len(q["stops"]) == 3 and q["stops"][1]["new"]
    assert abs(q["stops"][2]["done"] - (620.0 + ins["delta"])) < 1e-6
    assert p["stops"][1]["done"] == 620.0 and len(p["stops"]) == 2


def test_route_rows_and_recommend():
    rows = sc.route_rows({1: [_near()], 2: [_far()]}, C, {}, {1: "가", 2: "나"}, 1)
    rec = sc.recommend(rows)
    first = {c["key"]: c["first"] for c in rec["criteria"]}
    assert first["near"] == 1 and first["move"] == 1 and first["delay"] == 1
    assert rec["overall"] == 1 and len(rec["criteria"]) == 5


def test_weekday_filter():
    assert sc.route_rows({1: [_near()]}, dict(C, weekdays=[2]), {}, {}, 1) == []


def test_assign_all_sequential():
    c2 = dict(C, id="c2", lng=127.025)
    out = sc.assign_all({1: [_near()], 2: [_far()]}, [C, c2], {}, {1: "가", 2: "나"}, 1)
    assert [s["mid"] for s in out["steps"]] == [1, 1]
    assert sum(1 for s in out["plans"][1][0]["stops"] if s["new"]) == 2
    assert all(not s["new"] for s in out["plans"][2][0]["stops"])

# [P9-1b] 추가 시간 = 같은 추정식 차이 × 실측 배율 + 머무는 시간
def test_delta_not_below_dwell_when_actual_leg_long():
    p = _near()
    p["stops"][1]["leg_min"] = 30.0
    ins = sc.try_insert(p, C)
    assert ins["delta"] >= sc.DWELL_MIN and ins["dkm"] >= 0


def test_same_spot_adds_dwell_only():
    ins = sc.try_insert(_near(), dict(C, lng=127.01))
    assert abs(ins["delta"] - sc.DWELL_MIN) < 1e-9 and ins["dkm"] == 0


def _mid(day):
    return _plan(2, [
        {"id": 5, "lat": 37.505, "lng": 127.04, "done": 600.0, "target": None, "leg_min": 8.0, "leg_km": 3.0},
        {"id": 6, "lat": 37.505, "lng": 127.05, "done": 610.0, "target": None, "leg_min": 3.0, "leg_km": 1.2},
    ], day=day)


def test_few_route_ranked_last():   # [P9-1d] 비교 노선을 원거리 아닌 곳(약 1.9km)으로
    rows = sc.route_rows({1: [_near()], 2: [_mid("2026-11-02"), _mid("2026-11-03")]}, C, {}, {1: "가", 2: "나"}, 3)
    rec = sc.recommend(rows)
    first = {c["key"]: c["first"] for c in rec["criteria"]}
    assert first["near"] == 2 and first["move"] == 2 and rec["overall"] == 2

# [P9-1c] 대신 노선 제외 · 물류 효율 = 추가 비용 (노선 비율 희석 아님)
def test_support_route_excluded():
    n = [dict(_near(), day=f"2026-11-0{i}") for i in (2, 3, 4)]
    s3 = [dict(_near(), mid=3, day=f"2026-11-0{i}") for i in (2, 3)]
    pl = {1: n, 3: s3}
    assert sc.support_mids(pl) == {3}
    rows = sc.route_rows(pl, C, {}, {1: "가", 3: "대신"}, 3)
    rec = sc.recommend(rows)
    first = {c["key"]: c["first"] for c in rec["criteria"]}
    assert rec["overall"] == 1 and first["move"] == 1
    assert [r for r in rows if r["mid"] == 3][0]["support"]


def test_cost_criterion_uses_added_cost_not_dilution():
    pl = {1: [_near()], 2: [dict(_near(), mid=2)]}
    costs = {1: {"cost_per_min": 200, "cost_day": 100000, "rev_day": 2000000},
             2: {"cost_per_min": 300, "cost_day": 400000, "rev_day": 2000000}}
    rows = sc.route_rows(pl, dict(C, daily_revenue=100000), costs, {1: "가", 2: "나"}, 1)
    by = {r["mid"]: r for r in rows}
    assert not by[1]["support"] and not by[2]["support"]
    assert by[2]["d_ratio"] < by[1]["d_ratio"]
    assert {c["key"]: c["first"] for c in sc.recommend(rows)["criteria"]}["cost"] == 1
    assert abs(by[1]["new_ratio"] - by[1]["add_cost"] / 100000) < 1e-12
    assert by[1]["d_total"] < by[2]["d_total"]


# [P9-1d] 원거리 제외 · 동률 폭 · 개별 종합 = 함께 배치
def test_far_route_excluded_and_tie_rank():
    rows = sc.route_rows({1: [_near()], 2: [_far()]}, C, {}, {1: "가", 2: "나"}, 1)
    sc.recommend(rows)
    by = {r["mid"]: r for r in rows}
    assert by[2]["far"] and not by[1]["far"] and not by[2]["eligible"] and by[1]["eligible"]
    rk = sc._order([{"mid": 1, "v": 10.0}, {"mid": 2, "v": 10.5}, {"mid": 3, "v": 12.0}],
                   lambda r: r["v"], lambda r: 0, 1.0)[1]
    assert rk == {1: 1, 2: 1, 3: 3}


def test_assign_matches_overall():
    pl = {1: [_near()], 2: [_mid("2026-11-02")]}
    costs = {1: {"cost_per_min": 300, "cost_day": 100000, "rev_day": 2000000},
             2: {"cost_per_min": 200, "cost_day": 100000, "rev_day": 2000000}}
    rows = sc.route_rows(pl, C, costs, {1: "가", 2: "나"}, 1)
    overall = sc.recommend(rows)["overall"]
    out = sc.assign_all(pl, [C], costs, {1: "가", 2: "나"}, 1)
    assert overall is not None and out["steps"][0]["mid"] == overall

# [P9-1e] 동점 = 안전 비율 우선 · 추천 없음 = 조건부 후보
def _row(mid, **k):
    r = {"mid": mid, "near_m": 300.0, "near_n": 5, "ok_share": 1.0, "safe_share": 1.0, "late_med": 0.0,
         "delta_med": 6.0, "dkm_med": 0.1, "add_cost": 1800.0, "after_med": 30.0, "few": False, "support": False}
    r.update(k)
    return r


def test_overall_tie_prefers_safe():
    a = _row(1, ok_share=0.96, safe_share=0.5, after_med=7.0)
    b = _row(2, near_m=450.0, delta_med=10.0, dkm_med=1.7, add_cost=2000.0, after_med=60.0)
    rec = sc.recommend([a, b])
    assert b["score"] < a["score"] and rec["overall"] == 2   # [P9-1g] 지연 기준 = 안전 비율 → b 단독 1순위


def test_fallback_when_none_eligible():   # [P9-4a] 기준선 없음 · 조건을 켰을 때만 조건부
    rec = sc.recommend([_row(1, ok_share=0.7), _row(2, ok_share=0.5, near_m=5000.0)])
    assert rec["overall"] == 1 and rec["status"] == "tight"
    rec = sc.recommend([_row(1, ok_share=0.7), _row(2, ok_share=0.5, near_m=5000.0)], {"min_ok": 0.8})
    assert rec["overall"] is None and rec["fallback"] == 1 and rec["status"] == "conditional"

# [P9-1f] 함께 배치 단계별 비교 — 첫 줄 = 고른 노선
def test_assign_steps_have_top():
    pl = {1: [_near()], 2: [_mid("2026-11-02")]}
    costs = {1: {"cost_per_min": 300, "cost_day": 100000, "rev_day": 2000000},
             2: {"cost_per_min": 200, "cost_day": 100000, "rev_day": 2000000}}
    st = sc.assign_all(pl, [C], costs, {1: "가", 2: "나"}, 1)["steps"][0]
    assert st["top"] and st["top"][0]["mid"] == st["mid"]
    assert {"score", "delta_med", "after_med", "safe_share", "eligible"} <= set(st["top"][0])
    assert st["status"] in ("ok", "tight")   # [P9-1g]


# [P9-1g] 지연 1분 기준 · 지연 기준 = 안전 비율 · 결과 상태 · 실패 원인 · 시각 민감도
def test_late_grace_one_minute():
    assert not sc._late(None) and not sc._late(-0.5) and sc._late(-1.0)
    d = sc.try_insert(_near(), C)["delta"]
    ins = sc.try_insert(_near(target_b=620.0 + d - 0.5), dict(C, target=612.0))
    assert ins["k"] == 1 and not ins["fail"]


def test_delay_criterion_prefers_safe():
    a = _row(1, ok_share=0.947, safe_share=0.579)
    b = _row(2, ok_share=0.944, safe_share=0.944)
    first = {c["key"]: c["first"] for c in sc.recommend([a, b])["criteria"]}
    assert first["delay"] == 2


def test_status_tight_conditional_far_none():
    assert sc.recommend([_row(1, safe_share=0.4)])["status"] == "tight"
    r = sc.recommend([_row(1, ok_share=0.7, fail_down=6, blockers=[("서울새담치과", 3)])])
    assert r["status"] == "tight" and r["overall"] == 1 and "서울새담치과" in r["reason"]   # [P9-4a]
    r = sc.recommend([_row(1, ok_share=0.7)], {"min_ok": 0.8})
    assert r["status"] == "conditional" and r["fallback"] == 1
    r = sc.recommend([_row(1, near_m=5000.0)])
    assert r["status"] == "far" and r["fallback"] is None
    assert sc.recommend([])["status"] == "none"


def test_summarize_fail_causes():
    s = sc.summarize([_near(target_b=623.0)], dict(C, target=625.0))
    assert s["fail_down"] == 1 and s["fail_new"] == 0 and s["blockers"][0][0] == "x"


def test_target_sens():
    by = sc.target_sens({1: [_near()]}, C, [1], ("10:00", "13:00"))[0]["by"]
    assert by[0]["ok_share"] == 0 and by[1]["ok_share"] == 1


# [P9-1h] 빼기 = 뒤 배송지 앞당김 · 조정안(옮기기·순서 바꾸기)
def test_remove_stop_shifts_earlier():
    p = _near()
    q, save = sc.remove_stop(p, 1)
    assert len(q["stops"]) == 1 and save >= sc.DWELL_MIN
    assert abs(q["stops"][0]["done"] - (620.0 - save)) < 1e-9 and p["stops"][1]["done"] == 620.0
    assert sc.remove_stop(p, 99) == (p, 0.0)


def test_adjust_move_blocker():
    r2 = _plan(2, [
        {"id": 7, "lat": 37.50, "lng": 127.06, "done": 600.0, "target": None, "leg_min": 25.0, "leg_km": 8.0},
        {"id": 8, "lat": 37.50, "lng": 127.065, "done": 610.0, "target": None, "leg_min": 3.0, "leg_km": 1.0},
    ])
    pl, nm, cand = {1: [_near(target_b=623.0)], 2: [r2]}, {1: "가", 2: "나"}, dict(C, target=612.0)
    rows = sc.route_rows(pl, cand, {}, nm, 1)
    rec = sc.recommend(rows)
    assert rec["status"] == "tight" and rec["overall"] == 1   # [P9-4a]
    adj = sc.adjust(pl, cand, rows, rec, {}, nm, 1)
    assert adj["blockers"][0]["key"] == 2 and adj["blockers"][0]["recv"] == 2
    mv = [x for x in adj["items"] if x["kind"] == "move"]
    assert mv and mv[0]["new"]["ok_share"] == 1 and mv[0]["recv"][0]["mid"] == 2
    assert adj["items"][0]["kind"] in ("advance", "move")
    assert sc.adjust(pl, cand, rows, {"status": "ok"}, {}, nm, 1)["items"] == []


# [P9-2] 조정안 정리 · 좌표
def test_drop_dominated():
    def it(keys, ok, safe, net):
        return {"stops": [{"key": k} for k in keys], "new": {"ok_share": ok}, "safe_min": safe, "net_min": net}
    a, b, c = it([1], .84, .42, 7.4), it([1, 2], .84, .21, 13.7), it([1, 3], .95, .3, 9.0)
    assert sc.drop_dominated([a, b, c]) == [a, c]


def test_adjust_stops_have_coords():
    r2 = _plan(2, [
        {"id": 7, "lat": 37.50, "lng": 127.06, "done": 600.0, "target": None, "leg_min": 25.0, "leg_km": 8.0},
        {"id": 8, "lat": 37.50, "lng": 127.065, "done": 610.0, "target": None, "leg_min": 3.0, "leg_km": 1.0},
    ])
    pl, nm, cand = {1: [_near(target_b=623.0)], 2: [r2]}, {1: "가", 2: "나"}, dict(C, target=612.0)
    rows = sc.route_rows(pl, cand, {}, nm, 1)
    adj = sc.adjust(pl, cand, rows, sc.recommend(rows), {}, nm, 1)
    assert adj["blockers"][0]["lat"] == 37.50 and adj["items"]
    assert all(s["lat"] is not None and s["lng"] is not None for it in adj["items"] for s in it["stops"])


# [P9-3] NAVER 확인 — 대표 날 · 실제 추가 시간 재판정
def test_verify_days_one_day():
    v = sc.verify_days([_near()], C)
    assert len(v) == 1 and v[0]["day"] == "2026-11-02" and "est_delta" in v[0]
    assert (v[0]["next"] is None) == (v[0]["k"] == 2)


def test_verify_eval_recheck():
    plan = _near(target_b=622.0)
    vp = {"k": 1, "prev": {"lat": 37.50, "lng": 127.01, "name": "x", "done": 600.0},
          "next": {"lat": 37.50, "lng": 127.03, "name": "x", "leg_min": 10.0, "leg_km": 2.5}, "est_delta": 5.0}
    r = sc.verify_eval(plan, C, vp, 6.0, 6.0, 1.0, 1.0)
    assert abs(r["delta"] - (2.0 + sc.DWELL_MIN)) < 1e-9 and r["dkm"] == 0.0
    assert r["fail"] and r["newly"] == ["x"]
    end = dict(vp, k=2, next=None)
    assert abs(sc.verify_eval(plan, C, end, 3.0)["delta"] - (3.0 + sc.DWELL_MIN)) < 1e-9


# [P9-3b] 가까운 노선 = 주 담당 배송지 · 근접 순위는 거리만 · NAVER 시각 보정
def _stop(i, lng, done=600.0):
    return {"id": i, "lat": 37.50, "lng": lng, "done": done, "target": None, "leg_min": 5.0, "leg_km": 1.0}


def test_near_uses_main_owner():
    d = ("2026-11-02", "2026-11-03", "2026-11-04")
    p1 = [_plan(1, [_stop(10, 127.025)], day=x) for x in d]
    p2 = [_plan(2, [_stop(20, 127.06)] + ([_stop(10, 127.025, 620.0)] if i < 2 else []), day=x) for i, x in enumerate(d)]
    by = {r["mid"]: r for r in sc.route_rows({1: p1, 2: p2}, C, {}, {1: "가", 2: "나"}, 3)}
    assert by[1]["near_m"] < 500 and by[1]["near_basis"] == "own" and by[1]["near_v"] == 3
    assert by[2]["near_m"] > 3000 and by[2]["near_basis"] == "own" and not by[2]["support"]


def test_near_rank_ignores_added_minutes():
    a = _row(1, near_m=1381.0, delta_med=38.0)
    b = _row(2, near_m=1672.0, delta_med=20.0)
    c = _row(3, near_m=372.0, delta_med=8.0)
    rec = sc.recommend([a, b, c])
    near = next(x for x in rec["criteria"] if x["key"] == "near")
    assert near["first"] == 3 and near["second"] == 1
    assert a["far"] and a["far_min"] and not a["far_m"] and not b["far"]
    assert rec["overall"] == 3


def test_time_factor_and_verify_scaled():
    assert sc.time_factor(13.1, 20.3) == 13.1 / 20.3
    assert sc.time_factor(1.3, 2.9) == 0.5 and sc.time_factor(10, 5) == 1.5
    assert sc.time_factor(None, 5) == 1.0 and sc.time_factor(5, 0) == 1.0
    vp = {"k": 1, "prev": {"lat": 37.50, "lng": 127.01, "name": "x", "done": 600.0},
          "next": {"lat": 37.50, "lng": 127.03, "name": "x", "leg_min": 10.0, "leg_km": 2.5}, "est_delta": 5.0}
    r = sc.verify_eval(_near(), C, vp, 8.0, 8.0, 1.0, 1.0, f=0.75)
    assert abs(r["delta"] - (2.0 + sc.DWELL_MIN)) < 1e-9


# [P9-4a] 날 분류 · 출발 앞당김 · 조건
def test_classify_and_regroup_cover_day():
    d = [f"2026-11-0{i}" for i in (2, 3, 4)]
    own1 = [_plan(1, [_stop(10, 127.025), _stop(11, 127.03)], day=x) for x in d]
    own3 = [_plan(3, [_stop(30, 127.2)], day=x) for x in d]
    cover = _plan(3, [_stop(10, 127.025), _stop(11, 127.03)], day="2026-11-05")
    pl = {1: own1, 3: own3 + [cover]}
    cls = sc.classify_days(pl)
    assert cls["2026-11-05:3"][:2] == ("cover", 1) and cls["2026-11-02:1"][0] == "own"
    rg = sc.regroup(pl, cls)
    assert len(rg[1]) == 4 and rg[1][-1]["cover_by"] == 3 and rg[1][-1]["key"] == "2026-11-05:1" and len(rg[3]) == 3
    pl2 = {1: own1 + [_plan(1, [_stop(11, 127.03)], day="2026-11-05")], 3: own3 + [cover]}
    assert sc.classify_days(pl2)["2026-11-05:3"][0] == "mixed"


def test_advance_item_when_blocked():
    pl, cand = [_near(target_b=623.0)], dict(C, target=612.0)
    need = sc.advance_need(pl, cand)
    assert len(need) == 1 and need[0] and need[0] > 0
    base = sc.route_rows({1: pl}, cand, {}, {1: "가"}, 1)[0]
    it = sc.advance_item(pl, cand, base, 1, {1: "가"}, {})
    assert it["kind"] == "advance" and it["advance_min"] == need[0] and it["new"]["ok_share"] == 1 and it["stops"] == []


def test_condition_max_add():
    rows = [_row(1, delta_med=35.0), _row(2, near_m=900.0, delta_med=12.0)]
    sc.recommend(rows)
    assert rows[0]["far_min"] and rows[0]["eligible"]
    rows = [_row(1, delta_med=35.0), _row(2, near_m=900.0, delta_med=12.0)]
    rec = sc.recommend(rows, {"max_add": 30.0})
    assert rec["overall"] == 2 and not rows[0]["cond_ok"]


def test_shift_drops_base_late_target():   # [P9-4a-2]
    q = sc._shift(_near(target_b=615.0), 10)   # 2번 = 원래 5분 늦음
    assert q["stops"][1]["target"] is None and q["stops"][1]["done"] == 610.0
    assert sc._shift(_near(target_b=630.0), 3)["stops"][1]["target"] == 630.0



def test_summarize_days_detail():
    """[P9-4b-1] 날짜별 판정 — 넣는 위치와 앞·뒤 배송지 일치 · 출발 추정 · kind."""
    from app.services import sim_calc as sc2
    st = [{"id": 1, "aids": [1], "name": "A", "lat": 37.501, "lng": 127.0, "done": 600.0, "target": 690.0,
           "leg_min": 5.0, "leg_km": 1.0, "new": False},
          {"id": 2, "aids": [2], "name": "B", "lat": 37.502, "lng": 127.0, "done": 610.0, "target": 640.0,
           "leg_min": 5.0, "leg_km": 1.0, "new": False}]
    plan = {"key": "2026-12-01:1", "day": "2026-12-01", "wd": 0, "mid": 1, "origin": (37.5, 127.0), "stops": st}
    cand = {"id": "n1", "name": "N", "lat": 37.5015, "lng": 127.0, "target": None, "dwell": None}
    d = sc2.summarize([plan], cand)["days"][0]
    k = d["k"]
    assert d["day"] == "2026-12-01" and d["kind"] in ("ok", "tight")
    assert d["prev"] == ("출발지" if k == 0 else st[k - 1]["name"])
    assert d["next"] == (st[k]["name"] if k < len(st) else None)
    assert d["dep"] == sc2.min_to_hm(600.0 - 5.0 - sc2.DWELL_MIN) and d["dep_dev"] == 0.0
    assert d["base_late"] is False and d["blk"] is None



def test_recommend_same_address_first():
    """[P9-4b-2] 자기 배송지 30m 안 노선 = 운행 적음이어도 우선 추천."""
    from app.services import sim_calc as sc2
    base = {"support": False, "near_basis": "own", "ok_share": 1.0, "safe_share": 1.0, "late_med": 0.0,
            "fail": 0, "n": 10, "near_v": 5}
    rows = [dict(base, mid=1, name="A", near_m=10.0, near_name="성수오피스", few=True, delta_med=4.5,
                 dkm_med=0.0, add_cost=1000.0, after_med=30.0),
            dict(base, mid=2, name="B", near_m=800.0, near_name="X", few=False, delta_med=3.0,
                 dkm_med=0.1, add_cost=500.0, after_med=40.0)]
    rec = sc2.recommend(rows)
    assert rec["overall"] == 1 and rec["same_addr"] == [1]
    assert rec["reason"].startswith("동일 주소")
    rec2 = sc2.recommend([dict(r, near_m=r["near_m"] + 100) for r in rows])
    assert rec2["overall"] == 2 and rec2["same_addr"] == []


def test_route_seq_and_extra():   # [P9-4c]
    p = _near()
    ins = sc.try_insert(p, C)
    seq = sc.route_seq(p, C, ins)
    assert seq[0]["state"] == "origin" and seq[0]["name"] == "출발지" and len(seq) == 4
    assert sum(1 for x in seq if x["new"]) == 1 and seq[ins["k"] + 1]["new"]
    ins2 = sc.try_insert(p, dict(C, extra=5.0))
    assert ins2["k"] == ins["k"] and abs(ins2["delta"] - (ins["delta"] + 5.0)) < 1e-6
    rows = sc.route_rows({1: [_near()]}, C, {}, {1: "가"}, 1, None, {1: 5.0})
    assert rows[0]["real"] == 5.0 and rows[0]["sample"]["route"][0]["state"] == "origin"
