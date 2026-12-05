"""HTTP routes. Handlers stay thin; logic lives in services."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from agentforge import __version__
from agentforge.api.schemas import HealthResponse, StatusResponse
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/api/v1/status", response_model=StatusResponse)
async def status(services: ServicesDep) -> StatusResponse:
    providers = await services.storage.list_providers()
    return StatusResponse(
        version=__version__,
        provider_count=len(providers),
        default_workspace=str(services.settings.default_workspace.resolve()),
    )
