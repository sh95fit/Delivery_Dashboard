from app import permissions
from app.permissions import resolve
from app.services import permission_service as ps

OLD_KEYS = {"routes", "fuel", "worklog_close", "worklog_export", "incentive_rates"}


def test_write_ops_map_to_page():
    assert resolve("/worklogs/day/2026-10-01", "PUT") == ("worklogs", "U")
    assert resolve("/fuel/logs", "POST") == ("vehicles", "C")          # 유류비 → 차량
    assert resolve("/workers/rates/5", "DELETE") == ("workers", "D")


def test_merged_pages():
    # 근무 마감/재오픈 → 근무 U, 내보내기 → 근무 R
    assert resolve("/worklogs/close", "POST") == ("worklogs", "U")
    assert resolve("/worklogs/reopen", "POST") == ("worklogs", "U")
    assert resolve("/worklogs/export", "GET") == ("worklogs", "R")
    assert resolve("/worklogs/export/plan", "GET") == ("worklogs", "R")
    # 인센티브 단가·품목·특수수당 → 인센티브 R/U
    assert resolve("/incentive/rates", "GET") == ("incentive", "R")
    assert resolve("/incentive/rates", "POST") == ("incentive", "U")
    assert resolve("/incentive/extra-items/3", "DELETE") == ("incentive", "U")
    assert resolve("/incentive/extras", "PUT") == ("incentive", "U")
    # 경로 → 대시보드
    assert resolve("/routes/2026-11-19/refresh", "POST") == ("dashboard", "C")
    assert resolve("/routes/2026-11-19/7/preview", "POST") == ("dashboard", "R")
    assert resolve("/routes/2026-11-19/preview-all", "POST") == ("dashboard", "R")
    assert resolve("/routes/2026-11-19", "GET") == ("dashboard", "R")
    # 유류비 → 차량
    assert resolve("/fuel/export", "GET") == ("vehicles", "R")
    assert resolve("/fuel/logs", "GET") == ("vehicles", "R")


def test_login_only_and_unmapped():
    assert resolve("/me", "GET") == (None, "R")
    assert resolve("/managers", "GET")[0] is None
    assert resolve("/vehicles", "GET")[0] is None
    assert resolve("/admin", "GET") == (None, None)
    assert resolve("/allowlist", "GET") == (None, None)
    assert resolve("/internal-targets", "POST") == ("internal", "C")
    assert resolve("/internal-targets/search", "GET") == ("internal", "C")
    assert resolve("/logistics/export", "GET") == ("logistics", "C")
    assert resolve("/workers/import/accounts", "GET") == ("workers", "C")
    assert resolve("/nonsense", "GET") == (None, None)


def test_api_prefix_and_order():
    assert resolve("/api/fuel/logs", "POST") == ("vehicles", "C")
    assert resolve("/worklogs/close/check", "GET") == ("worklogs", "R")


def test_rules_use_only_official_keys():
    """RULES의 페이지키는 공식 키 목록 안에만 있어야 하고, 옛 키는 없어야 한다."""
    pages = {page for _, _, page, _ in permissions.RULES if page}
    assert pages <= set(permissions.PAGE_KEYS)
    assert not (pages & OLD_KEYS)
    assert not (set(permissions.PAGE_KEYS) & OLD_KEYS)


# --- P11-c 판정 규칙 (DB 없이 판정 함수만 검증) ---

def test_no_account_no_access(monkeypatch):
    monkeypatch.setattr(ps, "is_super", lambda e: False)
    monkeypatch.setattr(ps, "perm_of", lambda e: None)
    assert permissions.allowed("x@a.com", None, "R") is False
    assert permissions.allowed("x@a.com", "dashboard", "R") is False


def test_super_allows_all(monkeypatch):
    monkeypatch.setattr(ps, "is_super", lambda e: True)
    monkeypatch.setattr(ps, "perm_of", lambda e: None)
    assert permissions.allowed("m@a.com", "workers", "D") is True


def test_grants_crud(monkeypatch):
    grants = {"worklogs": {"R": True, "C": True, "U": False, "D": False}}
    monkeypatch.setattr(ps, "is_super", lambda e: False)
    monkeypatch.setattr(ps, "perm_of", lambda e: grants)
    assert permissions.allowed("u@a.com", None, "R") is True
    assert permissions.allowed("u@a.com", "worklogs", "R") is True
    assert permissions.allowed("u@a.com", "worklogs", "C") is True
    assert permissions.allowed("u@a.com", "worklogs", "U") is False   # 마감 불가
    assert permissions.allowed("u@a.com", "vehicles", "R") is False


def test_require_admin_routes_map_to_grants():
    # Step3-9: 관제 제외·직원식·경로 갱신 라우터가 require_admin(권한셋 판정)을 쓰므로 매핑이 정확해야 한다
    assert resolve("/control-excludes", "POST") == ("dashboard", "C")
    assert resolve("/control-excludes/3", "DELETE") == ("dashboard", "D")
    assert resolve("/internal-targets/search", "GET") == ("internal", "C")
    assert resolve("/internal-targets", "POST") == ("internal", "C")
    assert resolve("/internal-targets/5", "DELETE") == ("internal", "D")
    assert resolve("/routes/2026-12-01/7/refresh", "POST") == ("dashboard", "C")
    assert resolve("/vehicles", "POST") == ("vehicles", "C")
    assert resolve("/vehicles/3", "PUT") == ("vehicles", "U")
    assert resolve("/vehicles/3", "DELETE") == ("vehicles", "D")


def test_is_admin_email_removed():
    import app.auth as auth
    assert not hasattr(auth, "is_admin_email")


def test_worker_history_check_is_read():
    """Step3-12b: 저장 전 확인(check)은 저장하지 않는 미리보기 → R. 실제 저장은 C/U/D 그대로."""
    from app.permissions import resolve
    assert resolve("/workers/3/accounts/check", "POST") == ("workers", "R")
    assert resolve("/api/workers/3/vehicles/check", "POST") == ("workers", "R")
    assert resolve("/workers/3/accounts", "POST") == ("workers", "C")
    assert resolve("/workers/accounts/5", "PUT") == ("workers", "U")
    assert resolve("/workers/vehicles/5", "DELETE") == ("workers", "D")
    assert resolve("/workers/3/vehicle-days", "POST") == ("workers", "C")


def test_incentive_writes_are_update():
    """Step3-13: 인센티브 쓰기는 모두 U, 조회는 R."""
    from app.permissions import resolve
    assert resolve("/incentive/qty-adjustments", "POST") == ("incentive", "U")
    assert resolve("/incentive/qty-adjustments/3/delete", "POST") == ("incentive", "U")
    assert resolve("/incentive/exclusions", "POST") == ("incentive", "U")
    assert resolve("/incentive/exclusions/3", "DELETE") == ("incentive", "U")
    assert resolve("/incentive/holds/2026-12-01", "POST") == ("incentive", "U")
    assert resolve("/api/incentive/owners/2026-12-01", "PUT") == ("incentive", "U")
    assert resolve("/incentive/people", "GET") == ("incentive", "R")
    assert resolve("/incentive/rates", "GET") == ("incentive", "R")


def test_refund_reasons_use_sales():
    """[P7-1a] 환불 사유 관리 = 매출 관리 권한. 조회·미리보기 R, 편집 U. /revenue는 기존대로 대시보드 R."""
    assert resolve("/refund-reasons/taxonomy", "GET") == ("sales", "R")
    assert resolve("/api/refund-reasons/groups", "GET") == ("sales", "R")
    assert resolve("/refund-reasons/preview", "POST") == ("sales", "R")
    assert resolve("/refund-reasons/categories", "POST") == ("sales", "U")
    assert resolve("/refund-reasons/categories/3", "PUT") == ("sales", "U")
    assert resolve("/refund-reasons/keywords/3", "DELETE") == ("sales", "U")
    assert resolve("/refund-reasons/memo-overrides", "PUT") == ("sales", "U")
    assert resolve("/refund-reasons/row-overrides/9", "DELETE") == ("sales", "U")
    assert resolve("/refund-reasons/keywords/3", "PATCH") == (None, None)
    assert resolve("/revenue/summary", "GET") == ("dashboard", "R")


def test_refund_history_perm():
    """[P7-1b-2] 기록 조회 = R, 되돌리기 = U."""
    assert resolve("/refund-reasons/history", "GET") == ("sales", "R")
    assert resolve("/refund-reasons/history/3/undo", "POST") == ("sales", "U")
