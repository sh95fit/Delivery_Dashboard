-- P7-0b 환불 사유 = 카테고리 - 키워드 (관리자 편집). 047의 정규식 규칙 표는 쓰지 않으므로 삭제
-- 분류 순서: 건별 지정 > 메모 묶음 지정 > 자동(키워드). 자동: 0개 = 미분류, 2개 이상 = 복수사유
DROP TABLE IF EXISTS refund_reason_rules;

CREATE TABLE IF NOT EXISTS refund_categories (
    id SERIAL PRIMARY KEY,
    major TEXT NOT NULL,
    name TEXT NOT NULL UNIQUE,
    sort INTEGER NOT NULL DEFAULT 0,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- kind: contains = 포함, exact = 메모 전체 일치, exclude = 함께 있으면 이 카테고리 제외
-- 비교는 띄어쓰기·기호 제거 + 소문자 (revenue_facts_calc.norm)
CREATE TABLE IF NOT EXISTS refund_keywords (
    id SERIAL PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES refund_categories(id) ON DELETE CASCADE,
    keyword TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'contains' CHECK (kind IN ('contains', 'exact', 'exclude')),
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (category_id, keyword, kind)
);

-- 같은 메모(정리한 글자열) 묶음에 카테고리 지정
CREATE TABLE IF NOT EXISTS refund_memo_overrides (
    memo_norm TEXT PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES refund_categories(id) ON DELETE CASCADE,
    sample_memo TEXT,
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 환불 한 건(order-details.id)에 카테고리 지정 — 묶음 지정보다 우선
CREATE TABLE IF NOT EXISTS refund_row_overrides (
    detail_id INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES refund_categories(id) ON DELETE CASCADE,
    memo_at_set TEXT,
    updated_by TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 기본 카테고리·키워드 (2026-08~12 환불 메모 49종 149건 기준). revenue_facts_calc.DEFAULT_TAXONOMY와 같아야 함(테스트로 확인)
INSERT INTO refund_categories (major, name, sort) VALUES
('배송', '배송지연', 10),
('배송', '배송 누락', 20),
('배송', '파손·쏟아짐', 30),
('배송', '수거 문제', 40),
('품질', '이물질', 50),
('품질', '변질', 60),
('품질', '조리·식감', 70),
('구성', '구성 누락', 80),
('운영', '주문 오류', 90),
('운영', '혜택·차감', 100),
('운영', '취소', 110)
ON CONFLICT (name) DO NOTHING;

INSERT INTO refund_keywords (category_id, keyword, kind)
SELECT c.id, k.keyword, k.kind
FROM (VALUES
('배송지연', '지연', 'contains'),
('배송지연', '늦게도착', 'contains'),
('배송 누락', '배송누락', 'contains'),
('배송 누락', '전구성누락', 'contains'),
('배송 누락', '미배송', 'contains'),
('파손·쏟아짐', '파손', 'contains'),
('파손·쏟아짐', '터짐', 'contains'),
('파손·쏟아짐', '쏟아', 'contains'),
('파손·쏟아짐', '깨짐', 'contains'),
('수거 문제', '수거', 'contains'),
('이물질', '이물', 'contains'),
('이물질', '머리카락', 'contains'),
('이물질', '벌레', 'contains'),
('변질', '변질', 'contains'),
('변질', '상함', 'contains'),
('변질', '곰팡', 'contains'),
('변질', '쉼', 'contains'),
('조리·식감', '식감', 'contains'),
('조리·식감', '덜익', 'contains'),
('조리·식감', '설익', 'contains'),
('구성 누락', '누락', 'contains'),
('구성 누락', '빠짐', 'contains'),
('구성 누락', '미포함', 'contains'),
('구성 누락', '소스', 'exact'),
('주문 오류', '오주문', 'contains'),
('주문 오류', '주문실수', 'contains'),
('주문 오류', '오수정', 'contains'),
('주문 오류', '타회사', 'contains'),
('주문 오류', '소통미스', 'contains'),
('주문 오류', '중복주문', 'contains'),
('혜택·차감', '차감', 'contains'),
('혜택·차감', '혜택', 'contains'),
('취소', '취소', 'contains'),
('취소', '지연', 'exclude')
) AS k(cat, keyword, kind)
JOIN refund_categories c ON c.name = k.cat
ON CONFLICT (category_id, keyword, kind) DO NOTHING;
