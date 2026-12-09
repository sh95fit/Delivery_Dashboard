-- P7-2b-2 판매된 모든 상품 행 (라인업 + 기타) + 가격 유형. 판매 − 환불 합계 = orders.total_amount
CREATE TABLE IF NOT EXISTS fact_sale_line (
    work_date    DATE    NOT NULL,
    detail_id    BIGINT  NOT NULL,
    order_id     BIGINT  NOT NULL,
    account_id   INT     NULL,
    address_id   INT     NULL,
    delivery_id  TEXT    NULL,
    source       TEXT    NULL,
    product_id   INT     NOT NULL,
    product_name TEXT    NULL,
    lineup       TEXT    NULL,                 -- gajung/fresh/light/pilot, NULL = 기타 상품
    meal         TEXT    NOT NULL,             -- 라인업 = 상품 식사, 기타 = 배송 건 → 주문 식사
    route_meal   TEXT    NOT NULL,             -- 배송 건 → 주문 식사 (매니저·노선용)
    is_refund    BOOLEAN NOT NULL,
    is_internal  BOOLEAN NOT NULL,
    cancelled    BOOLEAN NOT NULL,
    qty          INT     NOT NULL,
    price        INT     NOT NULL,
    base_price   INT     NULL,
    kind         TEXT    NOT NULL,             -- price_kind 키, 환불 행 = 'refund'
    rule_id      INT     NULL,
    amount_vat   BIGINT  NOT NULL,
    amount_ex    BIGINT  NOT NULL,
    impact_vat   BIGINT  NOT NULL,             -- (판매 단가 − 기준가) × 수량
    impact_ex    BIGINT  NOT NULL,
    PRIMARY KEY (work_date, detail_id)
);
CREATE INDEX IF NOT EXISTS ix_fact_sale_line_product ON fact_sale_line (work_date, product_id);
CREATE INDEX IF NOT EXISTS ix_fact_sale_line_account ON fact_sale_line (work_date, account_id);
ALTER TABLE fact_day ADD COLUMN IF NOT EXISTS lines_diff BIGINT NULL;   -- 상품 행 합계 − 주문 합계 (0 = 정상)
