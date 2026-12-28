"""Deploy settings and deployments of a project (#92). Owners only."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agentforge.api.auth_routes import caller
from agentforge.models import Deployment
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
BASE = "/api/v1/projects/{project_id}"
Command = Annotated[str, Field(max_length=2000)]


class DeployIn(BaseModel):
    """A field left out is kept. `webhook` is write-only; an empty string removes it."""

    deploy_command: Command | None = None
    rollback_command: Command | None = None
    webhook: str | None = Field(default=None, max_length=1000)
    auto: bool | None = None


class DeployOut(BaseModel):
    deploy_command: str
    rollback_command: str
    has_webhook: bool
    auto: bool


async def _owner(project_id: str, services: Services) -> str:
    await services.projects.require_role(caller(), project_id, "owner")
    return caller().name


async def _config(project_id: str, services: Services) -> DeployOut:
    config = await services.deployments.config(project_id)
    return DeployOut(
        deploy_command=config.deploy_command,
        rollback_command=config.rollback_command,
        has_webhook=bool(config.webhook),
        auto=config.auto,
    )


@router.get(f"{BASE}/deploy", response_model=DeployOut)
async def get_deploy(project_id: str, services: ServicesDep) -> DeployOut:
    await _owner(project_id, services)
    return await _config(project_id, services)


@router.put(f"{BASE}/deploy", response_model=DeployOut)
async def set_deploy(project_id: str, body: DeployIn, services: ServicesDep) -> DeployOut:
    await _owner(project_id, services)
    changes = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump().items()}
    await services.deployments.configure(project_id, changes)
    return await _config(project_id, services)


@router.get(f"{BASE}/deployments", response_model=list[Deployment])
async def list_deployments(project_id: str, services: ServicesDep) -> list[Deployment]:
    await _owner(project_id, services)
    return await services.deployments.list(project_id)


@router.post(f"{BASE}/deployments/rollback", response_model=Deployment, status_code=201)
async def request_rollback(project_id: str, services: ServicesDep) -> Deployment:
    """Creates a pending rollback; approving it runs it."""
    user = await _owner(project_id, services)
    return await services.deployments.request_rollback(project_id, user)


@router.post(f"{BASE}/deployments/{{deployment_id}}/approve", response_model=Deployment)
async def approve(project_id: str, deployment_id: str, services: ServicesDep) -> Deployment:
    user = await _owner(project_id, services)
    return await services.deployments.approve(project_id, deployment_id, user)


@router.post(f"{BASE}/deployments/{{deployment_id}}/reject", response_model=Deployment)
async def reject(project_id: str, deployment_id: str, services: ServicesDep) -> Deployment:
    user = await _owner(project_id, services)
    return await services.deployments.reject(project_id, deployment_id, user)
