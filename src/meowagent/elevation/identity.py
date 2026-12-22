"""Private identity RPC for the unprivileged Web worker. Never proxy /internal/."""
from dataclasses import asdict
from typing import Literal

from fastapi import Depends
from pydantic import BaseModel, Field

from ..web.schemas import CredentialsInput, LoginInput, PasswordInput, TotpChange, TotpSetup
from ..web.security import verify_csrf


class Session(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    csrf: str = Field(default="", max_length=128)


def install_identity(app, auth, staff_only):
    from fastapi import APIRouter

    router = APIRouter(prefix="/internal/auth", dependencies=[Depends(staff_only)])

    def authorized(session):
        context = auth.authenticate(session.token)
        verify_csrf(context.csrf_token, session.csrf)
        return context

    @router.post("/login")
    def login(payload: LoginInput):
        # Do not trust client addresses supplied by the worker.
        return auth.login(payload.username, payload.password, "account:" + payload.username, payload.code)

    @router.post("/session")
    def session_info(session: Session):
        return asdict(auth.authenticate(session.token))

    @router.post("/logout")
    def logout(session: Session):
        auth.logout(authorized(session))
        return {"ok": True}

    @router.post("/credentials")
    def credentials(session: Session, payload: CredentialsInput):
        return auth.change_credentials(authorized(session), **payload.model_dump())

    @router.post("/password")
    def password(session: Session, payload: PasswordInput):
        auth.change_password(authorized(session), payload.current_password, payload.new_password)
        return {"ok": True}

    @router.post("/setup")
    def setup(session: Session, payload: TotpSetup):
        return auth.manage_totp(authorized(session), payload.password, "setup")

    @router.post("/totp/{action}")
    def totp(action: Literal["enable", "disable"], session: Session, payload: TotpChange):
        return auth.manage_totp(authorized(session), payload.password, action, payload.code, payload.enrollment)

    app.include_router(router)
