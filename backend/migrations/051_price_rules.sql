-- P7-2b-1 가격 규칙(50% 할인·프로모션가 등) + 계약 단가 변경 기록
-- 계약 단가(account_product_policy)는 운영 DB에 이력이 없어 스냅샷 저장 때 바뀐 것만 여기 남긴다
CREATE TABLE IF NOT EXISTS price_rules (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    mode        TEXT NOT NULL CHECK (mode IN ('ratio', 'amount')),   -- ratio = 기준가 × 값, amount = 고정 금액
    value       NUMERIC(12, 4) NOT NULL CHECK (value >= 0),
    product_ids INT[] NULL,                                          -- NULL = 모든 상품
    sort        INT NOT NULL DEFAULT 100,
    active      BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by  TEXT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO price_rules (name, mode, value, sort) VALUES
    ('50% 할인', 'ratio', 0.5, 10),
    ('프로모션가', 'amount', 2200, 20)
ON CONFLICT (name) DO NOTHING;

CREATE TABLE IF NOT EXISTS policy_price_log (
    id             BIGSERIAL PRIMARY KEY,
    policy_id      INT NOT NULL,
    account_id     INT NOT NULL,
    product_id     INT NOT NULL,
    price          INT NULL,
    block          SMALLINT NULL,
    change         TEXT NOT NULL CHECK (change IN ('seed', 'new', 'price', 'block', 'deleted')),
    src_updated_at TIMESTAMP NULL,
    seen_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_policy_price_log_key ON policy_price_log (account_id, product_id, seen_at);
