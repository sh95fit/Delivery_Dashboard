-- P8-0b-2b 비용 배분 (날짜 × 계정 × 줄). 줄 = 배송 건(stop) 또는 부가 포인트(extra). 기준은 ROADMAP.md 2장
-- 이 파일에는 콜론과 퍼센트 기호를 쓰지 않는다 (마이그레이션 실행기가 text() 사용)
CREATE TABLE IF NOT EXISTS fact_cost_stop (
    work_date DATE NOT NULL,
    manager_key INTEGER NOT NULL,
    line_no INTEGER NOT NULL,
    row_kind VARCHAR(5) NOT NULL CHECK (row_kind IN ('stop', 'extra')),
    extra_kind VARCHAR(16),
    stop_key TEXT,
    prev_stop_key TEXT,
    ref_stop_key TEXT,
    cluster_id INTEGER,
    cluster_size INTEGER,
    account_id INTEGER,
    address_id INTEGER,
    meal VARCHAR(10),
    is_internal BOOLEAN NOT NULL DEFAULT FALSE,
    drive_ms BIGINT NOT NULL DEFAULT 0,
    dwell_ms BIGINT NOT NULL DEFAULT 0,
    extra_ms BIGINT NOT NULL DEFAULT 0,
    entry_ms BIGINT NOT NULL DEFAULT 0,
    dist_m BIGINT NOT NULL DEFAULT 0,
    entry_m BIGINT NOT NULL DEFAULT 0,
    flags TEXT[] NOT NULL DEFAULT '{}',
    labor BIGINT NOT NULL DEFAULT 0,
    labor_est BIGINT NOT NULL DEFAULT 0,
    ot_expected BIGINT NOT NULL DEFAULT 0,
    incentive BIGINT NOT NULL DEFAULT 0,
    extras BIGINT NOT NULL DEFAULT 0,
    vat BIGINT NOT NULL DEFAULT 0,
    vehicle BIGINT NOT NULL DEFAULT 0,
    fuel BIGINT NOT NULL DEFAULT 0,
    fuel_est BIGINT NOT NULL DEFAULT 0,
    cost_total BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (work_date, manager_key, line_no)
);
CREATE INDEX IF NOT EXISTS ix_fact_cost_stop_account ON fact_cost_stop (account_id, work_date);
CREATE INDEX IF NOT EXISTS ix_fact_cost_stop_stop ON fact_cost_stop (work_date, stop_key);

ALTER TABLE fact_cost_month ADD COLUMN IF NOT EXISTS alloc_version VARCHAR(20);
ALTER TABLE fact_cost_month ADD COLUMN IF NOT EXISTS alloc_saved_at TIMESTAMPTZ;
ALTER TABLE fact_cost_month ADD COLUMN IF NOT EXISTS alloc_issues JSONB;
