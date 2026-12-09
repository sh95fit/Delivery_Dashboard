-- P8-0a 물류비 스냅샷: 날짜 × 계정 (logistics_service.cost_view 결과를 옮겨 적음 — 직접 고치지 않음)
-- 한 달 단위로 저장 (차량비 재배분·인력 부가세 반올림이 월 기준). 다시 저장 = cost_facts_service
CREATE TABLE IF NOT EXISTS fact_cost_day (
    work_date       DATE    NOT NULL,
    manager_key     INTEGER NOT NULL,              -- manager_id, -1 = 계정 미지정
    manager_id      INTEGER NULL,
    manager_name    TEXT    NULL,
    labor           BIGINT  NOT NULL DEFAULT 0,
    labor_est       BIGINT  NOT NULL DEFAULT 0,
    ot_expected     BIGINT  NOT NULL DEFAULT 0,
    incentive       BIGINT  NOT NULL DEFAULT 0,
    extras          BIGINT  NOT NULL DEFAULT 0,
    vat             BIGINT  NOT NULL DEFAULT 0,
    vehicle         BIGINT  NOT NULL DEFAULT 0,
    fuel            BIGINT  NOT NULL DEFAULT 0,
    fuel_est        BIGINT  NOT NULL DEFAULT 0,
    cost_total      BIGINT  NOT NULL DEFAULT 0,    -- COST_KEYS 합
    ncp_fuel        BIGINT  NOT NULL DEFAULT 0,    -- 참고(합계 제외)
    calc_fuel       BIGINT  NOT NULL DEFAULT 0,
    route_m         BIGINT  NOT NULL DEFAULT 0,
    route_ms        BIGINT  NOT NULL DEFAULT 0,
    cancel_loss     BIGINT  NOT NULL DEFAULT 0,
    net_revenue_ref BIGINT  NOT NULL DEFAULT 0,    -- cost_view 매출(주력 라인업) 참고만. 분석 매출 = fact_stop_day·fact_sale_line
    PRIMARY KEY (work_date, manager_key)
);
CREATE TABLE IF NOT EXISTS fact_cost_month (
    month      DATE PRIMARY KEY,
    to_date    DATE   NOT NULL,
    version    TEXT   NOT NULL,
    cost_total BIGINT NOT NULL DEFAULT 0,
    n_rows     INTEGER NOT NULL DEFAULT 0,
    issues     JSONB  NOT NULL DEFAULT '[]',
    timing     JSONB  NOT NULL DEFAULT '{}',
    saved_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
