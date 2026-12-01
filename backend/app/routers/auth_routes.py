from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import text

from app.auth import oauth, set_session_cookie
from app.database import get_dash_engine
from app.services import account_service, permission_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/login")
async def login(request: Request, switch: int = 0):
    redirect_uri = "https://dashboard.lunchlab.me/api/auth/callback"
    extra = {"prompt": "select_account"} if switch else {}
    return await oauth.google.authorize_redirect(request, redirect_uri, **extra)


@router.get("/callback")
async def auth_callback(request: Request):
    token = await oauth.google.authorize_access_token(request)
    userinfo = token.get("userinfo") or {}
    email = (userinfo.get("email") or "").strip().lower()
    # P11 Step3-3: 첫 로그인 = 초대 수락 (유효한 초대 + 접근 규칙이 모두 있을 때만 활성화)
    if email:
        account_service.accept_on_login(email)
    # P11-c: 초대 수락 계정 + 접근 규칙(또는 시스템 마스터)만 로그인 허용
    if not email or not permission_service.can_login(email):
        # Step3-9: 거부 사유(inactive|expired|not_invited) + 로그인 시도한 계정을 화면에 표시
        q = {"error": account_service.login_block_reason(email) if email else "not_invited"}
        if email:
            q["email"] = email
        return RedirectResponse(url=f"/login?{urlencode(q)}", status_code=302)
    with get_dash_engine().connect() as conn:
        conn.execute(text("UPDATE accounts SET last_login_at = NOW() "
                          "WHERE lower(email) = :e AND deleted_at IS NULL"), {"e": email})
        conn.commit()
    response = RedirectResponse(url="/")
    set_session_cookie(response, email)
    return response


@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/")
    response.delete_cookie("lunchlab_session")
    return response
