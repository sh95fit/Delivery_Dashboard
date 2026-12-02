-- D1 배송지 제외 사유 추가 = mixed_skip (혼합 배송 미포함)
-- 이 파일에는 콜론과 퍼센트 기호를 쓰지 않는다 (마이그레이션 실행기가 text() 사용)
DO $$
DECLARE c TEXT;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = to_regclass('incentive_exclusions') AND contype = 'c'
               AND position('reason' in pg_get_constraintdef(oid)) > 0
    LOOP
        EXECUTE 'ALTER TABLE incentive_exclusions DROP CONSTRAINT ' || quote_ident(c);
    END LOOP;
END $$;
ALTER TABLE incentive_exclusions ADD CONSTRAINT ck_inc_excl_reason
    CHECK (reason IN ('quick', 'other_manager', 'not_delivered', 'mixed_skip', 'other'));
