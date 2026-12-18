-- P8-a-21 백업 관리자 (연차·부재 시 대신 배송). 매출·비용 분석 분류에만 쓰임, 물류비 금액 불변
ALTER TABLE workers ADD COLUMN IF NOT EXISTS backup_manager BOOLEAN NOT NULL DEFAULT FALSE;
