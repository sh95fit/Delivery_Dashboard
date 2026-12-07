-- P7-1b-2 환불 사유 지정 변경 기록 — 묶음·건별 지정/해제 전후를 남겨 되돌릴 수 있게 한다
-- 카테고리 FK 없음: 카테고리가 바뀌거나 꺼져도 기록은 유지 (이름은 당시 값으로 저장)
CREATE TABLE IF NOT EXISTS refund_override_log (
    id SERIAL PRIMARY KEY,
    target TEXT NOT NULL CHECK (target IN ('memo', 'row')),
    target_key TEXT NOT NULL,              -- memo_norm 또는 detail_id
    sample_memo TEXT,
    before_category_id INTEGER,            -- NULL = 지정 없음(자동 분류)
    after_category_id INTEGER,             -- NULL = 지정 해제
    before_name TEXT,
    after_name TEXT,
    changed_by TEXT,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_refund_override_log_at ON refund_override_log (changed_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_refund_override_log_key ON refund_override_log (target, target_key);
