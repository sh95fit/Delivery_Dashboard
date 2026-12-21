"""[P8-0a] 물류비 스냅샷 저장 (ANALYTICS.md 3·6장) — cost_view 날짜 × 계정을 그대로 옮겨 적는다.

- 원천 = logistics_service.cost_view(월 1일, 말일|오늘, cells_out=True). 숫자 재계산 없음
- 항상 한 달 단위 (차량비 재배분 = 같은 달 운행일, 인력 부가세 = 사람·월 반올림)
- 이번 달·지난달은 하루 1번 다시 저장, 그 이전은 저장본. VERSION 변경·--force = 다시 저장
    python -m app.services.cost_facts_service 2025-12 2026-12 [--force]
"""
from __future__ import annotations

import json
import logging
import sys

from sqlalchemy import text

from app.database import get_dash_engine
from app.services import cost_facts_calc as cc
from app.services import dash_db
from app.services import logistics_service as ls
from app.services.manager_service import today

logger = logging.getLogger("cost_facts")

_K = cc.COST_KEYS + cc.REF_KEYS
SQL_INS = (f"INSERT INTO fact_cost_day (work_date, manager_key, manager_id, manager_name, {', '.join(_K)}, cost_total, net_revenue_ref) "
           f"VALUES (:work_date, :manager_key, :manager_id, :manager_name, {', '.join(':' + k for k in _K)}, :cost_total, :net_revenue_ref)")
SQL_MONTH = """
INSERT INTO fact_cost_month (month, to_date, version, cost_total, n_rows, issues, timing, saved_at)
VALUES (:m, :to, :ver, :cost, :n, CAST(:issues AS JSONB), CAST(:timing AS JSONB), NOW())
ON CONFLICT (month) DO UPDATE SET to_date = EXCLUDED.to_date, version = EXCLUDED.version,
    cost_total = EXCLUDED.cost_total, n_rows = EXCLUDED.n_rows, issues = EXCLUDED.issues,
    timing = EXCLUDED.timing, saved_at = NOW()
"""


def save_month(first, v: dict | None = None) -> dict:
    first = cc.month_first(first)
    rng = cc.save_range(first, today())
    if rng is None:
        return {"month": first.isoformat(), "skipped": "future"}
    a, b = rng
    v = v or ls.cost_view(a, b, cells_out=True)   # [P8-0c-1] 비교에 쓴 계산 재사용
    rows = cc.rows_of(v["cells"])
    bad = cc.check(rows, v["totals"])
    if bad:
        raise RuntimeError(f"{first:%Y-%m} 계정×일 합계 ≠ 물류비 합계: {bad}")
    with get_dash_engine().begin() as conn:
        conn.execute(text("DELETE FROM fact_cost_day WHERE work_date BETWEEN :a AND :b"),
                     {"a": first, "b": cc.month_last(first)})
        if rows:
            conn.execute(text(SQL_INS), rows)
        conn.execute(text(SQL_MONTH), {
            "m": first, "to": b, "ver": cc.VERSION, "cost": int(v["totals"]["cost_total"]), "n": len(rows),
            "issues": json.dumps(v.get("issues") or [], ensure_ascii=False, default=str),
            "timing": json.dumps(v.get("timing") or {}, default=str),
        })
    return {"month": first.isoformat(), "to": b.isoformat(), "rows": len(rows),
            "cost_total": int(v["totals"]["cost_total"]), "seconds": (v.get("timing") or {}).get("total")}


SQL_SAVED_ROWS = (f"SELECT work_date, manager_key, {', '.join(_K)}, cost_total, net_revenue_ref FROM fact_cost_day "
                  "WHERE work_date BETWEEN :a AND :b")


def refresh_stale(frm, to) -> dict:
    """[P8-0c-1] 이번 달·지난달이 아닌 달 = 지금 계산과 저장본을 칸 단위로 비교해 다르면 다시 저장.
    (나중에 넣은 과거 입력이 물류비 화면에만 반영되고 분석 화면 저장본에 안 들어가는 문제 방지)"""
    t = today()
    out: dict = {"saved": [], "same": [], "failed": []}
    if cc.month_first(to) < cc.month_first(frm):
        return out
    for m in cc.months_between(frm, to):
        rng = cc.save_range(m, t)
        if rng is None or cc.is_fresh(m, t):
            continue
        try:
            v = ls.cost_view(rng[0], rng[1], cells_out=True)
            n = cc.diff_rows(list(dash_db.rows(SQL_SAVED_ROWS, {"a": rng[0], "b": rng[1]})), cc.rows_of(v["cells"]))
            if n:
                out["saved"].append({**save_month(m, v), "changed_cells": n})
            else:
                out["same"].append(m.isoformat())
        except Exception as e:   # noqa: BLE001 — 한 달 실패가 나머지를 막지 않게
            logger.exception("cost_facts 재확인 %s 실패", m)
            out["failed"].append({"month": m.isoformat(), "error": str(e)})
    return out


def ensure_months(frm, to, force: bool = False) -> dict:
    t = today()
    with get_dash_engine().connect() as conn:
        saved = {r["month"]: dict(r) for r in conn.execute(text(
            "SELECT month, version, saved_at::date AS saved_on FROM fact_cost_month")).mappings()}
    done, failed, kept = [], [], []
    for m in cc.months_between(frm, to):
        if not cc.needs_save(m, saved.get(m), t, force):
            kept.append(m.isoformat())
            continue
        try:
            done.append(save_month(m))
        except Exception as e:   # noqa: BLE001 — 한 달 실패가 나머지를 막지 않게
            logger.exception("cost_facts %s 실패", m)
            failed.append({"month": m.isoformat(), "error": str(e)})
    return {"saved": done, "failed": failed, "kept": kept}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(args) != 2:
        sys.exit("사용법: python -m app.services.cost_facts_service 2025-12 2026-12 [--force]")
    if "--stale" in sys.argv:   # [P8-0c-1] 지난 달 저장본 재확인
        print(refresh_stale(args[0], args[1]))
        sys.exit(0)
    r = ensure_months(args[0], args[1], force="--force" in sys.argv)
    for x in r["saved"]:
        print("저장", x)
    print("유지", r["kept"])
    print("실패", r["failed"])
