-- P8-b-1c 매출·비용 분석 묶음 설정. 담당자가 지정한 것만 적용 (시스템 자동 묶음 없음)
-- same = 같은 고객사(이름만 나눠 등록) 구성원 account_id → 대표 target_account_id
-- attach = 부속 배송지 address_id → 본 배송지 target_address_id
-- keep = 묶지 않음 결정 기록 (account_id 작은 번호, target_account_id 큰 번호)
-- 분석 화면 표시 기준만 바뀜 (물류비·매출 관리·저장값 불변). 번호 = 운영 DB 고객사·배송지 번호
-- 이 파일에는 콜론과 퍼센트 기호를 쓰지 않는다 (마이그레이션 실행기가 text() 사용)

CREATE TABLE IF NOT EXISTS analysis_links (
    id SERIAL PRIMARY KEY,
    kind VARCHAR(10) NOT NULL CHECK (kind IN ('same', 'attach', 'keep')),
    account_id INTEGER,
    target_account_id INTEGER,
    address_id INTEGER,
    target_address_id INTEGER,
    label VARCHAR(100),
    memo TEXT,
    created_by VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_by VARCHAR(255),
    deleted_at TIMESTAMPTZ,
    CHECK ((kind = 'attach' AND address_id IS NOT NULL AND target_address_id IS NOT NULL
            AND address_id <> target_address_id)
        OR (kind <> 'attach' AND account_id IS NOT NULL AND target_account_id IS NOT NULL
            AND account_id <> target_account_id))
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_analysis_links_same
    ON analysis_links (account_id) WHERE kind = 'same' AND deleted_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_analysis_links_attach
    ON analysis_links (address_id) WHERE kind = 'attach' AND deleted_at IS NULL;

-- 기본 설정 (2026-12-22 담당자 확인). 한 번 들어간 뒤 해제해도 다시 넣지 않음
INSERT INTO analysis_links (kind, address_id, target_address_id, label, memo, created_by)
SELECT 'attach', 934, 400, '기린성형외과 세트 추가분',
       '세트4개/추가분 배송지 = 기린성형외과 배송에 함께 감 (2026-11-30부터 석식 무상분)', 'system'
WHERE NOT EXISTS (SELECT 1 FROM analysis_links WHERE kind = 'attach' AND address_id = 934);
INSERT INTO analysis_links (kind, account_id, target_account_id, label, memo, created_by)
SELECT 'same', 3270, 2443, '강북다인치과의원', '고객사 요청으로 층별 분리 등록 (2층)', 'system'
WHERE NOT EXISTS (SELECT 1 FROM analysis_links WHERE kind = 'same' AND account_id = 3270);
INSERT INTO analysis_links (kind, account_id, target_account_id, label, memo, created_by)
SELECT 'same', 3271, 2443, '강북다인치과의원', '고객사 요청으로 층별 분리 등록 (5층)', 'system'
WHERE NOT EXISTS (SELECT 1 FROM analysis_links WHERE kind = 'same' AND account_id = 3271);
