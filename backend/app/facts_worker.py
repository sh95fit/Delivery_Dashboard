"""[P8-0b-2e] 매일 스냅샷 채우기 작업 프로세스 (docker compose 서비스 facts_worker).

route_collector(경로 수집)와 분리. 하루 1번 FACTS_RUN_HOUR(기본 2시, KST) 이후 순서대로:
1) 매출 스냅샷 (fact_stop_day 등) 지난달 1일~그저께 — 배분의 배송 건 원천
2) 복귀 구간 (route_returns) 지난달 1일~어제 — 새 지점만 NAVER
3) 물류비 스냅샷 (fact_cost_day) 지난달 · 이번 달 (cost_facts_calc.needs_save 규칙)
1-1) [P8-0c-3] 35일 지난 매출 저장일 — 운영 DB 주문 합계와 다르면 다시 저장 (하루 최대 31일)
3-1) [P8-0c-1] 지지난달 이전 물류비 — 저장본 ≠ 지금 계산이면 다시 저장
4) 비용 배분 (fact_cost_stop) — 비용·매출이 배분보다 나중에 저장됐거나 배분 버전이 다른 달
오늘 돌았는지 = 이번 달 fact_cost_month.saved_at(KST 날짜) → 재시작해도 하루 1번. 단계 실패는 다음 단계를 막지 않음
    python -m app.facts_worker --once     # 지금 1회 실행
"""
from __future__ import annotations

import logging
import os
import sys
import time
from datetime import datetime, timedelta

from app.services import cost_alloc_calc as ca
from app.services import cost_alloc_service as cas
from app.services import cost_facts_service as cfs
from app.services import dash_db
from app.services import facts_schedule as fs
from app.services import revenue_facts_service as rfs
from app.services import route_return_service as rrs
from app.services.day_aggregate import KST

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("facts_worker")

RUN_HOUR = int(os.environ.get("FACTS_RUN_HOUR", "2"))
TICK_SEC = int(os.environ.get("FACTS_TICK_SEC", "600"))
ENABLED = os.environ.get("FACTS_WORKER_ENABLED", "1") == "1"

SQL_MONTHS = ("SELECT m.month, m.saved_at, m.alloc_version, m.alloc_saved_at, "   # [P8-0c-3] 그 달 매출 저장 시각
              "(SELECT MAX(d.saved_at) FROM fact_day d WHERE d.work_date >= m.month "
              "AND d.work_date < m.month + INTERVAL '1 month') AS rev_saved_at FROM fact_cost_month m")
SQL_SAVED_ON = "SELECT (saved_at AT TIME ZONE 'Asia/Seoul')::date AS saved_on FROM fact_cost_month WHERE month = :m"


def _step(name, fn, out):
    t = time.monotonic()
    try:
        out[name] = {"ok": True, "sec": round(time.monotonic() - t, 1), "result": fn()}
        out[name]["sec"] = round(time.monotonic() - t, 1)
    except Exception as e:  # noqa: BLE001
        logger.exception("facts %s 실패", name)
        out[name] = {"ok": False, "error": str(e)}


def _revenue(first, today, now):
    r = rfs.ensure_range(first, today, now)
    return {"saved": len(r.get("saved") or []), "failed": r.get("failed") or [], "pending": len(r.get("pending") or [])}


def _cost(first, today):
    r = cfs.ensure_months(first, today)
    return {"saved": [x.get("month") for x in r["saved"]], "failed": r["failed"], "kept": len(r["kept"])}


def _alloc():
    out = []
    for m in fs.alloc_targets(list(dash_db.rows(SQL_MONTHS, {})), ca.VERSION, cas.ANALYSIS_FROM):
        try:
            s = cas.save_month(m)
        except Exception as e:  # noqa: BLE001
            logger.exception("배분 저장 실패 %s", m)
            s = {"month": m.isoformat(), "error": str(e)}
        out.append({k: s[k] for k in ("month", "to", "issues", "saved", "error", "skipped") if k in s})
    return out


def _stale(first):
    """[P8-0c-1] ANALYSIS_FROM ~ 지지난달: 저장본 ≠ 지금 계산이면 다시 저장 → 다음 배분 단계가 그 달 배분도 다시 저장"""
    r = cfs.refresh_stale(cas.ANALYSIS_FROM, first - timedelta(days=1))
    return {"saved": [(x["month"], x["changed_cells"]) for x in r["saved"]], "same": len(r["same"]), "failed": r["failed"]}


def run_once(now=None) -> dict:
    now = now or datetime.now(KST)
    today = now.date()
    first = fs.prev_month_first(today)
    out = {"at": now.isoformat(timespec="seconds")}
    _step("revenue", lambda: _revenue(first, today, now), out)
    _step("revenue_old", lambda: rfs.recheck_old(now), out)   # [P8-0c-3]
    _step("returns", lambda: rrs.fill(first, today - timedelta(days=1)), out)
    _step("cost", lambda: _cost(first, today), out)
    _step("cost_stale", lambda: _stale(first), out)
    _step("alloc", _alloc, out)
    logger.info("facts run %s", out)
    return out


def main():
    if "--once" in sys.argv:
        print(run_once())
        return
    if not ENABLED:
        logger.info("facts worker 꺼짐 (FACTS_WORKER_ENABLED=0)")
        while True:
            time.sleep(3600)
    logger.info("facts worker start: run_hour=%02d:00 KST, tick=%ss", RUN_HOUR, TICK_SEC)
    last = None
    while True:
        try:
            now = datetime.now(KST)
            today = now.date()
            if now.hour >= RUN_HOUR and last != today:
                r = list(dash_db.rows(SQL_SAVED_ON, {"m": today.replace(day=1)}))
                saved_on = r[0]["saved_on"] if r else None
                if fs.due(now.hour, RUN_HOUR, last, saved_on, today):
                    run_once(now)
                else:
                    logger.info("facts: 오늘 이미 저장됨 (%s) — 건너뜀", saved_on)
                last = today
        except Exception:  # noqa: BLE001
            logger.exception("facts worker tick 실패")
        time.sleep(TICK_SEC)


if __name__ == "__main__":
    main()
