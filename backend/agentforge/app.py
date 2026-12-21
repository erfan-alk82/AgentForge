"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agentforge import __version__
from agentforge.api import (
    auth_routes,
    budget_routes,
    chat_routes,
    mcp_routes,
    memory_routes,
    package_routes,
    registry_routes,
    routes,
    skill_routes,
    template_routes,
    workflow_routes,
    workspace_routes,
)
from agentforge.auth import AuthManager, generate_token
from agentforge.config import Settings
from agentforge.errors import AppError
from agentforge.services import Services

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

EXEMPT_PATHS = {"/health"}
EXEMPT_PREFIXES = ("/api/v1/auth/", "/docs", "/openapi.json")


def create_app(
    settings: Settings | None = None, http_client: httpx.AsyncClient | None = None
) -> FastAPI:
    settings = settings or Settings.from_env()

    auth_manager = AuthManager(mode=settings.auth_mode)
    if settings.auth_mode == "local":
        # Per-launch bearer token, shown once on the console.
        token = settings.auth_token or generate_token()
        auth_manager.set_tokens(token)
        print(f"AgentForge local auth token: {token}")
    elif settings.auth_mode == "server" and settings.auth_token:
        auth_manager.set_tokens(settings.auth_token)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = Services.create(settings, http_client)
        await services.startup()
        app.state.services = services
        app.state.auth_manager = auth_manager
        try:
            yield
        finally:
            await services.shutdown()

    app = FastAPI(title="AgentForge", version=__version__, lifespan=lifespan)

    # Defend the local API against DNS rebinding and cross-site requests from
    # other pages open in the user's browser: this API can run host commands.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))

    @app.middleware("http")
    async def reject_foreign_origins(request: Request, call_next):  # type: ignore[no-untyped-def]
        origin = request.headers.get("origin")
        if (
            request.method in UNSAFE_METHODS
            and origin is not None
            and origin not in settings.allowed_origins
        ):
            return _error_response(403, "forbidden_origin", "Request origin is not allowed.")
        return await call_next(request)

    @app.middleware("http")
    async def require_auth(request: Request, call_next):  # type: ignore[no-untyped-def]
        path = request.url.path
        if path in EXEMPT_PATHS or path.startswith(EXEMPT_PREFIXES):
            return await call_next(request)
        auth: AuthManager = app.state.auth_manager
        if not auth.required():
            return await call_next(request)
        token = request.headers.get("authorization", "")
        if token.lower().startswith("bearer "):
            token = token[len("bearer "):]
        if not auth.verify(token):
            return _error_response(401, "unauthorized", "Authentication required.")
        return await call_next(request)

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        problems = [
            f"{'.'.join(str(p) for p in err['loc'][1:])}: {err['msg']}" for err in exc.errors()
        ]
        return _error_response(422, "validation_error", "; ".join(problems) or "Invalid request.")

    # Before routes.router so /agents/templates isn't read as an agent id.
    app.include_router(template_routes.router)
    # Before routes.router: /providers/registry must not be read as a provider id.
    app.include_router(registry_routes.router)
    app.include_router(auth_routes.router)
    app.include_router(routes.router)
    app.include_router(workflow_routes.router)
    app.include_router(workspace_routes.router)
    app.include_router(chat_routes.router)
    app.include_router(skill_routes.router)
    app.include_router(mcp_routes.router)
    app.include_router(budget_routes.router)
    app.include_router(memory_routes.router)
    app.include_router(package_routes.router)
    return app


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code, content={"error": {"code": code, "message": message}}
    )
