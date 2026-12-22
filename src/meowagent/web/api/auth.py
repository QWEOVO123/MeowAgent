import asyncio

from typing import Literal
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.dialects.sqlite import insert

from ..dependencies import authenticated, authorized_write
from ..models import UserAppearance
from ..schemas import AppearanceInput, CredentialsInput, LoginInput, PasswordInput, TotpSetup, TotpChange
from ..security import AuthContext, COOKIE_NAME

router = APIRouter(prefix="/auth", tags=["auth"])


def _profile(request: Request, user: dict):
    with request.app.state.database.session() as db:
        saved = db.get(UserAppearance, user["id"])
        appearance = {"theme": saved.theme, "accent": saved.accent} if saved else {"theme": "light", "accent": "#df702e"}
    return {**user, "appearance": appearance}


@router.post("/totp/setup")
def setup(payload: TotpSetup, request: Request, response: Response, context: AuthContext = Depends(authorized_write)):
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.auth.manage_totp(context, payload.password, "setup")


@router.post("/totp/{action}")
async def change_totp(action: Literal["enable", "disable"], payload: TotpChange, request: Request,
                      context: AuthContext = Depends(authorized_write)):
    result = await asyncio.to_thread(request.app.state.auth.manage_totp, context, payload.password, action,
                                     payload.code, payload.enrollment)
    request.app.state.realtime.revoke(context.user_id, except_session=context.session_hash)
    return result


@router.put("/appearance")
def save_appearance(payload: AppearanceInput, request: Request, context: AuthContext = Depends(authorized_write)):
    values = {"theme": payload.theme, "accent": payload.accent.lower()}
    with request.app.state.database.session() as db:
        statement = insert(UserAppearance).values(user_id=context.user_id, **values)
        db.execute(statement.on_conflict_do_update(index_elements=["user_id"], set_=values))
    return values


@router.post("/login")
def login(payload: LoginInput, request: Request, response: Response):
    token, user = request.app.state.auth.login(payload.username, payload.password, request.client.host if request.client else "local", payload.code)
    settings = request.app.state.settings
    secure = settings.cookie_secure if settings.cookie_secure is not None else request.url.scheme == "https"
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=secure, samesite="lax", max_age=settings.session_hours * 3600, path="/")
    return _profile(request, user)


@router.get("/me")
def me(request: Request, context: AuthContext = Depends(authenticated)):
    return _profile(request, {"id": context.user_id, "username": context.username, "csrf_token": context.csrf_token, "totp_enabled": context.totp_enabled})


@router.post("/logout")
async def logout(request: Request, response: Response, context: AuthContext = Depends(authorized_write)):
    await asyncio.to_thread(request.app.state.auth.logout, context)
    request.app.state.realtime.revoke(context.user_id, context.session_hash)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.post("/username")
async def username(payload: CredentialsInput, request: Request, response: Response, context: AuthContext = Depends(authorized_write)):
    name = await asyncio.to_thread(
        request.app.state.auth.change_credentials,
        context, payload.current_password, current_username=payload.current_username,
        new_username=payload.new_username, new_password=payload.new_password,
    )
    if payload.new_password is not None:
        request.app.state.realtime.revoke(context.user_id)
        response.delete_cookie(COOKIE_NAME, path="/")
    return _profile(request, {"id": context.user_id, "username": name, "csrf_token": context.csrf_token, "totp_enabled": context.totp_enabled})


@router.post("/password")
async def password(payload: PasswordInput, request: Request, response: Response, context: AuthContext = Depends(authorized_write)):
    await asyncio.to_thread(request.app.state.auth.change_password, context, payload.current_password, payload.new_password)
    request.app.state.realtime.revoke(context.user_id)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}
