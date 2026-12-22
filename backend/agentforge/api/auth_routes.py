"""Sign-in, sign-out and the caller's own account."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from agentforge.api.auth_middleware import bearer_token
from agentforge.auth import MAX_PASSWORD_CHARS, SESSION_COOKIE
from agentforge.errors import AppError, ConflictError
from agentforge.identity import Principal, current_principal
from agentforge.services import Services, get_services

router = APIRouter(prefix="/api/v1/auth")
ServicesDep = Annotated[Services, Depends(get_services)]
Password = Annotated[str, Field(min_length=1, max_length=MAX_PASSWORD_CHARS)]


class LoginIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    password: Password


class PasswordIn(BaseModel):
    current: Password
    new: Password


class MeOut(BaseModel):
    user_id: str
    name: str
    is_admin: bool
    mode: str = Field(description="local, users or off")


class LoginOut(MeOut):
    token: str = Field(description="For scripts and runners: Authorization: Bearer <token>.")


def caller() -> Principal:
    principal = current_principal.get()
    if principal is None:  # the middleware refuses such requests first
        raise AppError("login_required", "Sign in to continue.", status_code=401)
    return principal


def _me(principal: Principal, mode: str) -> MeOut:
    return MeOut(
        user_id=principal.user_id, name=principal.name, is_admin=principal.is_admin, mode=mode
    )


def _set_cookie(response: Response, request: Request, services: Services, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=services.settings.session_hours * 3600,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
        path="/",
    )


@router.post("/login", response_model=LoginOut)
async def login(
    body: LoginIn, request: Request, response: Response, services: ServicesDep
) -> LoginOut:
    token, principal = await services.auth.login(body.name, body.password)
    await services.projects.audit(principal, "", "POST", request.url.path, 200)
    _set_cookie(response, request, services, token)
    return LoginOut(**_me(principal, services.auth.mode).model_dump(), token=token)


@router.post("/logout", status_code=204)
async def logout(request: Request, services: ServicesDep) -> Response:
    await services.auth.logout(bearer_token(request) or request.cookies.get(SESSION_COOKIE, ""))
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me", response_model=MeOut)
async def me(services: ServicesDep) -> MeOut:
    return _me(caller(), services.auth.mode)


@router.post("/password", response_model=LoginOut)
async def change_password(
    body: PasswordIn, request: Request, response: Response, services: ServicesDep
) -> LoginOut:
    """Change your password. Every other session ends; this one gets a new token."""
    principal = caller()
    if principal.kind != "session":
        raise ConflictError("auth_local", "There is no password in local mode.")
    await services.auth.change_password(principal.user_id, body.current, body.new)
    token = await services.auth.new_session(principal.user_id)
    _set_cookie(response, request, services, token)
    return LoginOut(**_me(principal, services.auth.mode).model_dump(), token=token)


@router.post("/rotate", response_model=LoginOut)
async def rotate(request: Request, response: Response, services: ServicesDep) -> LoginOut:
    """Swap the current session token for a new one."""
    principal = caller()
    if principal.kind != "session":
        raise ConflictError("auth_local", "Restart the server to rotate the local token.")
    old = bearer_token(request) or request.cookies.get(SESSION_COOKIE, "")
    token = await services.auth.new_session(principal.user_id)
    await services.auth.logout(old)
    _set_cookie(response, request, services, token)
    return LoginOut(**_me(principal, services.auth.mode).model_dump(), token=token)
