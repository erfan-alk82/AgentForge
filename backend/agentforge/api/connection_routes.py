"""More GitHub connections, chosen per repository, and the GitHub App (ADR 0056)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agentforge import github_app
from agentforge.errors import AppError, ConflictError
from agentforge.github_service import DEFAULT_CONNECTION, GitHubError, GitHubService, check_repo
from agentforge.services import Services, get_services

router = APIRouter(prefix="/api/v1/integrations/github")
ServicesDep = Annotated[Services, Depends(get_services)]
NAME = r"^[A-Za-z0-9 _-]{1,40}$"


class TokenIn(BaseModel):
    name: str = Field(pattern=NAME)
    token: str = Field(min_length=10, max_length=300)


class UseIn(BaseModel):
    repo: str
    name: str | None = Field(default=None, max_length=40)


class StartIn(BaseModel):
    origin: str = Field(max_length=300)
    name: str = Field(default="AgentForge", pattern=r"^[A-Za-z0-9 _-]{1,34}$")
    organization: str = Field(default="", pattern=r"^[A-Za-z0-9-]{0,39}$")


class CompleteIn(BaseModel):
    code: str = Field(min_length=1, max_length=200)
    state: str = Field(min_length=1, max_length=100)


class InstallIn(BaseModel):
    installation_id: int
    name: str = Field(default=DEFAULT_CONNECTION, pattern=NAME)


def _key(kind: str) -> str:
    # Under "github:", so it is stored sealed; per signed-in person like the token.
    from agentforge.github_service import _setting_key

    return f"{_setting_key()}:{kind}"


async def _app(services: ServicesDep) -> dict[str, Any]:
    app = await services.storage.get_setting(_key("app"))
    if not app:
        raise ConflictError("no_app", "Create the GitHub App first.")
    return dict(app)


@router.get("/connections")
async def list_connections(services: ServicesDep) -> dict[str, Any]:
    github: GitHubService = services.github
    app = await services.storage.get_setting(_key("app"))
    found = await github.connections()
    found["app"] = app and {"slug": app["slug"], "url": f"{github.web_url}/apps/{app['slug']}"}
    return found


@router.post("/connections", status_code=204)
async def add_connection(body: TokenIn, services: ServicesDep) -> None:
    if body.name == DEFAULT_CONNECTION:
        raise AppError("invalid_name", "Give the connection another name.")
    await services.github.add_token(body.name, body.token.strip())


@router.delete("/connections/{name}", status_code=204)
async def remove_connection(name: str, services: ServicesDep) -> None:
    await services.github.disconnect(name)


@router.delete("/app", status_code=204)
async def forget_app(services: ServicesDep) -> None:
    await services.github.forget_app()


@router.put("/connections/repo", status_code=204)
async def use_connection(body: UseIn, services: ServicesDep) -> None:
    try:
        check_repo(body.repo)
    except GitHubError as exc:
        raise AppError("invalid_repo", str(exc)) from exc
    await services.github.use_for(body.repo, body.name)


@router.post("/app/start")
async def start_app(body: StartIn, services: ServicesDep) -> dict[str, Any]:
    """Nothing is created yet: the person submits the manifest to GitHub themselves."""
    web = services.github.web_url
    found = github_app.manifest(web, body.origin, body.name, body.organization)
    await services.storage.set_setting(_key("app_state"), {"state": found["state"]})
    return found


@router.post("/app/complete", status_code=204)
async def complete_app(body: CompleteIn, services: ServicesDep) -> None:
    expected = await services.storage.get_setting(_key("app_state"))
    if not expected or expected["state"] != body.state:
        raise ConflictError("bad_state", "This is not the app you started here. Start again.")
    github = services.github
    try:
        app = await github_app.convert(github.http, github.api_base, body.code)
    except GitHubError as exc:
        raise AppError("github_error", str(exc), status_code=502) from exc
    await services.storage.set_setting(_key("app"), app)
    await services.storage.set_setting(_key("app_state"), None)


@router.get("/app/installations")
async def list_installations(services: ServicesDep) -> list[dict[str, Any]]:
    github = services.github
    try:
        return await github_app.installations(github.http, github.api_base, await _app(services))
    except GitHubError as exc:
        raise AppError("github_error", str(exc), status_code=502) from exc


@router.post("/app/use", status_code=204)
async def use_installation(body: InstallIn, services: ServicesDep) -> None:
    app = await _app(services)
    connection = {
        "kind": "app",
        "app_id": app["app_id"],
        "pem": app["pem"],
        "installation_id": body.installation_id,
        "login": f"{app['slug']}[bot]",
    }
    github = services.github
    try:
        await github_app.installation_token(github.http, github.api_base, connection)
    except GitHubError as exc:
        raise AppError("github_auth", str(exc)) from exc
    await github.add(body.name, connection)
