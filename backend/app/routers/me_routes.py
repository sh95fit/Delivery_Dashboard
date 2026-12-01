from fastapi import APIRouter, Request

from app.auth import get_current_email
from app.services import permission_service

router = APIRouter(tags=["me"])


@router.get("/me")
async def me(request: Request):
    email = get_current_email(request)
    sup = permission_service.is_super(email)
    # 화면 권한은 grants로 판정 (frontend/src/layouts/perm.ts), 마스터 여부는 is_super
    return {"email": email, "is_super": sup, "grants": permission_service.perm_of(email)}

