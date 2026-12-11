-- P8-0b-1 비용 배분 준비. 퇴근 방식 구분과 복귀 구간 저장
-- 이 파일에는 콜론과 퍼센트 기호를 쓰지 않는다 (마이그레이션 실행기가 text() 사용)
-- end_mode 값 return 은 복귀 후 퇴근, last_stop 은 마지막 배송지에서 퇴근. 그날 마지막 회차에만 적용
ALTER TABLE worker_pay_rates ADD COLUMN IF NOT EXISTS end_mode VARCHAR(10) NOT NULL DEFAULT 'return'
    CHECK (end_mode IN ('return', 'last_stop'));
-- 그날 예외. 비우면 계약을 따름
ALTER TABLE work_logs ADD COLUMN IF NOT EXISTS end_mode VARCHAR(10)
    CHECK (end_mode IS NULL OR end_mode IN ('return', 'last_stop'));

-- 회차 마지막 완료 지점에서 출발지까지 NAVER 경로. 지점 좌표 소수 4자리 기준으로 한 번만 계산
CREATE TABLE IF NOT EXISTS route_returns (
    id BIGSERIAL PRIMARY KEY,
    from_key TEXT NOT NULL,
    origin_key TEXT NOT NULL,
    from_lat DOUBLE PRECISION NOT NULL,
    from_lng DOUBLE PRECISION NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'same', 'unreachable')),
    error_code INTEGER,
    distance_m INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    calc_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (from_key, origin_key)
);
