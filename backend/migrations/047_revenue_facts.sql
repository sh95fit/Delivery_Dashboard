-- P7-0 매출 분석 스냅샷 (ANALYTICS.md 3장)
-- 숫자는 build_day() 결과를 옮겨 적은 것 — 직접 고치지 않는다. 다시 저장 = revenue_facts_service
CREATE TABLE IF NOT EXISTS fact_day (
    work_date DATE PRIMARY KEY,
    mode TEXT NOT NULL,
    cache_version TEXT NOT NULL,
    stops INTEGER NOT NULL DEFAULT 0,
    meals INTEGER NOT NULL DEFAULT 0,
    gross_revenue BIGINT NOT NULL DEFAULT 0,
    refund_amount BIGINT NOT NULL DEFAULT 0,
    net_revenue BIGINT NOT NULL DEFAULT 0,
    internal_net BIGINT NOT NULL DEFAULT 0,
    cancel_loss BIGINT NOT NULL DEFAULT 0,
    refund_rows INTEGER NOT NULL DEFAULT 0,
    refund_diff INTEGER NOT NULL DEFAULT 0,
    totals JSONB NOT NULL DEFAULT '{}',
    by_lineup JSONB NOT NULL DEFAULT '{}',
    saved_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fact_stop_day (
    work_date DATE NOT NULL,
    stop_key TEXT NOT NULL,
    meal TEXT NOT NULL DEFAULT 'lunch',
    manager_id INTEGER,
    manager_name TEXT,
    address_id INTEGER,
    account_id INTEGER,
    address_name TEXT,
    sido TEXT,
    gu TEXT,
    lat DOUBLE PRECISION,
    lng DOUBLE PRECISION,
    is_internal BOOLEAN NOT NULL DEFAULT FALSE,
    cancelled BOOLEAN NOT NULL DEFAULT FALSE,
    delivered BOOLEAN NOT NULL DEFAULT FALSE,
    meals INTEGER NOT NULL DEFAULT 0,
    lunch_meals INTEGER NOT NULL DEFAULT 0,
    dinner_meals INTEGER NOT NULL DEFAULT 0,
    refund_qty INTEGER NOT NULL DEFAULT 0,
    gross_revenue BIGINT NOT NULL DEFAULT 0,
    refund_amount BIGINT NOT NULL DEFAULT 0,
    net_revenue BIGINT NOT NULL DEFAULT 0,
    internal_net BIGINT NOT NULL DEFAULT 0,
    cancel_loss BIGINT NOT NULL DEFAULT 0,
    lineups JSONB NOT NULL DEFAULT '{}',
    PRIMARY KEY (work_date, stop_key)
);
CREATE INDEX IF NOT EXISTS fact_stop_day_account_idx ON fact_stop_day (account_id);
CREATE INDEX IF NOT EXISTS fact_stop_day_gu_idx ON fact_stop_day (sido, gu);

CREATE TABLE IF NOT EXISTS fact_refund (
    work_date DATE NOT NULL,
    detail_id INTEGER NOT NULL,
    order_id INTEGER NOT NULL,
    account_id INTEGER,
    address_id INTEGER,
    delivery_id TEXT,
    source TEXT,
    product_id INTEGER NOT NULL,
    qty INTEGER NOT NULL DEFAULT 0,
    amount_vat INTEGER NOT NULL DEFAULT 0,
    amount_ex INTEGER NOT NULL DEFAULT 0,
    memo TEXT NOT NULL DEFAULT '',
    is_internal BOOLEAN NOT NULL DEFAULT FALSE,
    created_raw TIMESTAMP,
    PRIMARY KEY (work_date, detail_id)
);
CREATE INDEX IF NOT EXISTS fact_refund_account_idx ON fact_refund (account_id);

-- 환불 사유 분류 규칙 (memo 정규식, priority 오름차순 첫 일치). 비어 있으면 코드 기본값으로 채움
CREATE TABLE IF NOT EXISTS refund_reason_rules (
    id SERIAL PRIMARY KEY,
    priority INTEGER NOT NULL UNIQUE,
    pattern TEXT NOT NULL,
    major TEXT NOT NULL,
    minor TEXT NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
