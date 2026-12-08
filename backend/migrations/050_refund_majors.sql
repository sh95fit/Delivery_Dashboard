-- P7-1d 환불 사유 대분류 = 관리 목록 (자유 입력 → 선택). 오탈자로 대분류가 갈라지는 것을 막는다
-- refund_categories.major(이름)는 화면·분류 엔진·매출 API 호환용으로 유지하고, 서비스가 대분류 이름과 맞춰 둔다
CREATE TABLE IF NOT EXISTS refund_majors (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    sort INTEGER NOT NULL DEFAULT 0,
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 지금까지 쓴 대분류를 옮김 (앞뒤 공백 정리, 순서 = 소속 카테고리 중 가장 앞 순서)
INSERT INTO refund_majors (name, sort)
SELECT TRIM(major), MIN(sort) FROM refund_categories GROUP BY TRIM(major)
ON CONFLICT (name) DO NOTHING;

ALTER TABLE refund_categories ADD COLUMN IF NOT EXISTS major_id INTEGER REFERENCES refund_majors(id);
UPDATE refund_categories c SET major_id = m.id, major = m.name
FROM refund_majors m WHERE m.name = TRIM(c.major) AND c.major_id IS NULL;
ALTER TABLE refund_categories ALTER COLUMN major_id SET NOT NULL;
