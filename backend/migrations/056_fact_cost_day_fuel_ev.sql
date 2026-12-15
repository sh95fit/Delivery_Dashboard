-- [P8-a-6] 충전비(전기차) 구분: fuel+fuel_est 중 vehicles.fuel_type = ev 차량 몫. 참고 칸 (합계 제외, 이미 fuel에 포함)
ALTER TABLE fact_cost_day ADD COLUMN IF NOT EXISTS fuel_ev BIGINT NOT NULL DEFAULT 0;
