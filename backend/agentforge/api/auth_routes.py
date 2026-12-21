"""Authentication routes.

``GET /api/v1/auth/status`` reports whether auth is required and in which mode.
``POST /api/v1/auth/login`` returns the current bearer token in local mode so the
UI can sign in without the user copying it by hand. ``POST /api/v1/auth/logout``
rotates the token, invalidating the previous one after the grace window.
"""

from __future__ import annotations

from typing import Annotated

import secrets

from fastapi import APIRouter, Header, HTTPException, Request

from agentforge.auth import AuthManager

router = APIRouter()


def _auth_manager(request: Request) -> AuthManager:
    return request.app.state.auth_manager


@router.get("/api/v1/auth/status")
async def auth_status(request: Request) -> dict[str, object]:
    auth: AuthManager = _auth_manager(request)
    return {
        "mode": auth.mode,
        "token_required": auth.required(),
    }


@router.post("/api/v1/auth/login")
async def auth_login(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, object]:
    auth: AuthManager = _auth_manager(request)
    if not auth.required():
        return {"mode": auth.mode, "token_required": False}

    token = authorization or ""
    if token.lower().startswith("bearer "):
        token = token[len("bearer "):]

    # Local mode: hand back the per-launch token so the UI signs in without
    # copying it by hand. The caller is already on localhost.
    if auth.mode == "local" and auth.current:
        if not token or auth.verify(token):
            return {"mode": "local", "token": auth.current, "token_required": True}
        raise HTTPException(status_code=401, detail="invalid_token")

    # Server mode: confirm the presented bearer token is valid.
    if auth.mode == "server" and auth.verify(token):
        return {"mode": "server", "token_required": True}

    raise HTTPException(status_code=401, detail="invalid_token")


@router.post("/api/v1/auth/logout")
async def auth_logout(request: Request) -> dict[str, object]:
    auth: AuthManager = _auth_manager(request)
    if auth.current:
        # Rotate away from the current token so any leaked token stops working
        # after the grace window.
        auth.rotate(secrets.token_urlsafe(32))
    return {"ok": True}
