-- [P8-0b-6] 유류비 추정: 그달 주유 기록 없는 회사 차량(전기차 회사 충전 시설 등) = 경로 거리 x NCP 유류비(전기차 = 충전 단가). 물류비 합계(cost_total) 포함
ALTER TABLE fact_cost_day ADD COLUMN IF NOT EXISTS fuel_proxy BIGINT NOT NULL DEFAULT 0;
ALTER TABLE fact_cost_stop ADD COLUMN IF NOT EXISTS fuel_proxy BIGINT NOT NULL DEFAULT 0;
