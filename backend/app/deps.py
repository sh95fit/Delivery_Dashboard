"""라우터 공통. 권한 판정: require_admin = 권한셋(permissions.allowed), require_super = 시스템 마스터."""
import logging

from fastapi import Depends, HTTPException, Request

from app.auth import get_current_email

logger = logging.getLogger("api")


def require_admin(request: Request, email: str = Depends(get_current_email)) -> str:
    """[P11-a] 관리자 검사를 권한셋 판정으로 교체 — 미들웨어와 같은 로직(2중 방어)."""
    from app.permissions import allowed, resolve
    page, op = resolve(request.url.path, request.method)
    if not allowed(email, page, op):
        raise HTTPException(status_code=403, detail="권한이 없습니다")
    return email


def guard(fn, *args, fail: str = "처리 실패"):
    """ValueError → 400(메시지 그대로), 그 외 → 500."""
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception(fail)
        raise HTTPException(status_code=500, detail=f"{fail}: {exc}") from exc


def require_super(email: str = Depends(get_current_email)) -> str:
    """P11-b 시스템 어드민 전용 — 계정·권한셋·초대 API. grants와 무관."""
    from app.services import permission_service
    if not permission_service.is_super(email):
        raise HTTPException(status_code=403, detail="시스템 어드민만 가능합니다")
    return email


def memo(v: str | None) -> str | None:
    return (v or "").strip() or None
