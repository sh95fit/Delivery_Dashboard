-- [P8-0b-6] 유류비 참고 칸 (물류비 합계 cost_total 미포함 · 화면 '예상·추정 포함'에서만 더함)
--   fuel_proxy = 추정: 마감됐는데 주유 기록 없는 회사 차량(전기차 회사 충전 시설 등) 운행일 경로 × NAVER 유류비(전기차 = 충전 단가)
--   fuel_plan  = 예상 추가: 마감 전 달 차량별 한 달 예상 − 입력한 주유 기록
ALTER TABLE fact_cost_day ADD COLUMN IF NOT EXISTS fuel_proxy BIGINT NOT NULL DEFAULT 0;
ALTER TABLE fact_cost_day ADD COLUMN IF NOT EXISTS fuel_plan BIGINT NOT NULL DEFAULT 0;
ALTER TABLE fact_cost_stop DROP COLUMN IF EXISTS fuel_proxy;   -- 7d37ff0(미배포) 칸 정리 — 비용 배분은 기록 기준만
