"""Every request is authenticated before it reaches a route (#69).

A plain ASGI middleware, so it covers every path (also unknown ones and the API docs), leaves
streaming responses alone, and the caller it sets is visible to the route and its tasks.
"""

from __future__ import annotations

import logging
from urllib.parse import unquote

from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from agentforge.auth import SESSION_COOKIE
from agentforge.errors import AppError
from agentforge.identity import Principal, current_principal, current_scope
from agentforge.projects import SAFE_METHODS, required_role
from agentforge.services import Services

logger = logging.getLogger(__name__)

# A runner proves itself with its own token, which these routes check (ADR 0019).
RUNNER_PREFIX = "/api/v1/runner-agent"
PROJECT_HEADER = "x-agentforge-project"
# Event streams can't send headers, so the UI also keeps the choice in a cookie.
PROJECT_COOKIE = "agentforge_project"

# The only requests that need no credentials: the health check, and signing in.
PUBLIC = frozenset({("GET", "/health"), ("HEAD", "/health"), ("POST", "/api/v1/auth/login")})
# Signed by GitHub with a secret set here; the route checks that itself.
PUBLIC |= {("POST", "/api/v1/webhooks/github")}


def _refusal(status: int, code: str, message: str) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message}},
        headers=headers,
    )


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
        path = scope["path"]
        runner_call = path == RUNNER_PREFIX or path.startswith(RUNNER_PREFIX + "/")
        if runner_call or (scope["method"], path) in PUBLIC:
            await self.app(scope, receive, send)
            return
        connection = HTTPConnection(scope)
        services: Services = scope["app"].state.services
        auth = services.auth
        principal = await auth.authenticate(
            bearer_token(connection), connection.cookies.get(SESSION_COOKIE, "")
        )
        if principal is None:
            code, message = (
                ("login_required", "Sign in to continue.")
                if auth.mode == "users"
                else ("token_required", "This request needs the local API token.")
            )
            await _refusal(401, code, message)(scope, receive, send)
            return
        await self._in_project(scope, receive, send, connection, services, principal)

    async def _in_project(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        connection: HTTPConnection,
        services: Services,
        principal: Principal,
    ) -> None:
        """Pick the project, check the role there, then run the route inside both."""
        header = connection.headers.get(PROJECT_HEADER, "")
        requested = header or unquote(connection.cookies.get(PROJECT_COOKIE, ""))
        method, path = scope["method"], scope["path"]
        try:
            project = await services.projects.scope_for(principal, requested, explicit=bool(header))
        except AppError as exc:
            await _refusal(exc.status_code, exc.code, exc.message)(scope, receive, send)
            return

        async def audited(message: Message) -> None:
            if message["type"] == "http.response.start" and method not in SAFE_METHODS:
                try:
                    await services.projects.audit(
                        principal, project.project_id, method, path, message["status"]
                    )
                except Exception:  # the action already happened; still answer it
                    logger.exception("Could not record %s %s in the audit log", method, path)
            await send(message)

        role = required_role(method, path)
        if role is not None and not project.at_least(role):
            refusal = _refusal(403, "forbidden", f"This needs the {role} role in this project.")
            await refusal(scope, receive, audited)
            return
        actor = current_principal.set(principal)
        chosen = current_scope.set(project)
        try:
            await self.app(scope, receive, audited)
        finally:
            current_scope.reset(chosen)
            current_principal.reset(actor)
