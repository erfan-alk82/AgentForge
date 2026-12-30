"""HTTP routes for a project's connected GitHub repositories (#202).

Under /api/v1/settings, so changing them needs the project's owner and is audited.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from agentforge import label_start
from agentforge.errors import AppError
from agentforge.identity import project_for_new_rows
from agentforge.repos import AvailableRepo, RepoSettings, Repositories
from agentforge.services import Services, get_services

router = APIRouter(prefix="/api/v1/settings/github")
ServicesDep = Annotated[Services, Depends(get_services)]
RepoPath = "/repos/{owner}/{name}"


class ConnectIn(BaseModel):
    repo: str = Field(min_length=3, max_length=140, description="owner/name on GitHub")
    workspace: str | None = Field(default=None, max_length=1000)


class RepoIn(BaseModel):
    workspace: str | None = Field(default=None, max_length=1000)
    settings: RepoSettings = Field(default_factory=RepoSettings)


@router.get("/repos", response_model=Repositories)
async def list_repositories(services: ServicesDep) -> Repositories:
    return await services.repos.list()


@router.get("/available", response_model=list[AvailableRepo])
async def available_repositories(
    services: ServicesDep, q: Annotated[str, Query(max_length=140)] = ""
) -> list[AvailableRepo]:
    return await services.repos.available(q)


@router.get("/suggested-workspace", response_model=str | None)
async def suggested_workspace(
    services: ServicesDep, repo: Annotated[str, Query(min_length=3, max_length=140)]
) -> str | None:
    folders = {}
    for record in await services.workspaces.list():
        try:
            folders[record.path] = await services.workspaces.resolve_path(record.path)
        except AppError:
            continue  # the folder is gone
    return await services.repos.suggest_workspace(repo, folders)


@router.post("/repos", response_model=Repositories, status_code=201)
async def connect_repository(body: ConnectIn, services: ServicesDep) -> Repositories:
    return await services.repos.connect(body.repo, body.workspace)


@router.put("/defaults", response_model=Repositories)
async def set_repository_defaults(body: RepoSettings, services: ServicesDep) -> Repositories:
    return await services.repos.set_defaults(body)


@router.put(RepoPath, response_model=Repositories)
async def update_repository(
    owner: str, name: str, body: RepoIn, services: ServicesDep
) -> Repositories:
    return await services.repos.update(f"{owner}/{name}", body.workspace, body.settings)


@router.post(RepoPath + "/check", response_model=Repositories)
async def check_repository(owner: str, name: str, services: ServicesDep) -> Repositories:
    return await services.repos.refresh(f"{owner}/{name}")


@router.delete(RepoPath, response_model=Repositories)
async def disconnect_repository(owner: str, name: str, services: ServicesDep) -> Repositories:
    return await services.repos.disconnect(f"{owner}/{name}")


@router.get(RepoPath + "/label", response_model=label_start.LabelStatus)
async def label_rule(owner: str, name: str, services: ServicesDep) -> label_start.LabelStatus:
    return await label_start.status(services, project_for_new_rows(), f"{owner}/{name}")


@router.put(RepoPath + "/label", response_model=label_start.LabelStatus)
async def set_label_rule(
    owner: str, name: str, body: label_start.LabelRule, services: ServicesDep, request: Request
) -> label_start.LabelStatus:
    """Whoever saves this is the person whose rights the started tasks use."""
    project, repo = project_for_new_rows(), f"{owner}/{name}"
    await label_start.save(services, project, repo, body)
    if labels := getattr(request.app.state, "labels", None):
        labels.hint.set()  # look soon: the watching may have slowed down
    return await label_start.status(services, project, repo)
