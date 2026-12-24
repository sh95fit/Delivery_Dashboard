-- P8-b-2j-1 분석 노선 화면 조회 인덱스 (2026-12-24 측정 · 노선+기간 조회가 날짜 범위 전체를 읽고 노선으로 거르던 것)
-- 이 파일에는 콜론과 퍼센트 기호를 쓰지 않는다 (마이그레이션 실행기가 text() 사용)
CREATE INDEX IF NOT EXISTS ix_fact_stop_day_manager ON fact_stop_day (manager_id, work_date);
CREATE INDEX IF NOT EXISTS ix_fact_sale_line_delivery ON fact_sale_line (delivery_id, work_date) WHERE delivery_id IS NOT NULL;
ANALYZE fact_stop_day;
ANALYZE fact_sale_line;
