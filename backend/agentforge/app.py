"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agentforge import __version__
from agentforge.api import (
    auth_routes,
    automation_routes,
    budget_routes,
    chat_routes,
    connection_routes,
    data_routes,
    deploy_routes,
    issue_routes,
    mcp_routes,
    memory_routes,
    package_routes,
    project_routes,
    registry_routes,
    repo_routes,
    routes,
    runner_routes,
    skill_routes,
    spec_routes,
    task_routes,
    template_routes,
    workflow_routes,
    workspace_routes,
)
from agentforge.api.auth_middleware import AuthMiddleware
from agentforge.ci_fix import CiFixer
from agentforge.config import Settings
from agentforge.errors import AppError
from agentforge.label_start import LabelStarter
from agentforge.pausing import AutoContinuer
from agentforge.services import Services

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def create_app(
    settings: Settings | None = None, http_client: httpx.AsyncClient | None = None
) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = Services.create(settings, http_client)
        await services.startup()
        app.state.services = services
        app.state.ci = CiFixer(services)
        app.state.ci.start()
        continuer = AutoContinuer(services)
        continuer.start()
        app.state.continuer = continuer
        labels = LabelStarter(services)
        labels.start()
        app.state.labels = labels
        try:
            yield
        finally:
            await continuer.stop()
            await labels.stop()
            await app.state.ci.stop()
            await services.shutdown()

    app = FastAPI(title="AgentForge", version=__version__, lifespan=lifespan)

    # Added first, so it runs last: a foreign host or origin is refused before credentials.
    app.add_middleware(AuthMiddleware)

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

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, exc.details)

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
    app.include_router(routes.router)
    app.include_router(workflow_routes.router)
    app.include_router(workspace_routes.router)
    app.include_router(chat_routes.router)
    app.include_router(skill_routes.router)
    app.include_router(mcp_routes.router)
    app.include_router(budget_routes.router)
    app.include_router(memory_routes.router)
    app.include_router(package_routes.router)
    app.include_router(auth_routes.router)
    app.include_router(project_routes.router)
    app.include_router(runner_routes.router)
    app.include_router(spec_routes.router)
    app.include_router(task_routes.router)
    app.include_router(data_routes.router)
    app.include_router(deploy_routes.router)
    app.include_router(repo_routes.router)
    app.include_router(issue_routes.router)
    app.include_router(automation_routes.router)
    app.include_router(connection_routes.router)
    return app


def _error_response(
    status_code: int, code: str, message: str, details: dict[str, Any] | None = None
) -> JSONResponse:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse(status_code=status_code, content={"error": error})
