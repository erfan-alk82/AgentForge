"""Every request is authenticated before it reaches a route (#69).

A plain ASGI middleware, so it covers every path (also unknown ones and the API docs), leaves
streaming responses alone, and the caller it sets is visible to the route and its tasks.
"""

from __future__ import annotations

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from agentforge.auth import SESSION_COOKIE
from agentforge.identity import current_principal

# The only requests that need no credentials: the health check, and signing in.
PUBLIC = frozenset({("GET", "/health"), ("HEAD", "/health"), ("POST", "/api/v1/auth/login")})


def bearer_token(connection: HTTPConnection) -> str:
    scheme, _, token = connection.headers.get("authorization", "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


class AuthMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            return  # No route speaks anything else; refuse rather than skip the check.
        if (scope["method"], scope["path"]) in PUBLIC:
            await self.app(scope, receive, send)
            return
        connection = HTTPConnection(scope)
        auth = scope["app"].state.services.auth
        principal = await auth.authenticate(
            bearer_token(connection), connection.cookies.get(SESSION_COOKIE, "")
        )
        if principal is None:
            code, message = (
                ("login_required", "Sign in to continue.")
                if auth.mode == "users"
                else ("token_required", "This request needs the local API token.")
            )
            response = JSONResponse(
                status_code=401,
                content={"error": {"code": code, "message": message}},
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        token = current_principal.set(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            current_principal.reset(token)
