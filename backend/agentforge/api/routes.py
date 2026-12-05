"""HTTP routes. Handlers stay thin; logic lives in services."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from agentforge import __version__
from agentforge.api.schemas import (
    ConnectionTestOut,
    HealthResponse,
    ProviderCreate,
    ProviderOut,
    ProviderUpdate,
    StatusResponse,
)
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/api/v1/status", response_model=StatusResponse)
async def status(services: ServicesDep) -> StatusResponse:
    providers = await services.providers.list()
    return StatusResponse(
        version=__version__,
        provider_count=len(providers),
        default_workspace=str(services.settings.default_workspace.resolve()),
    )


# -- providers -------------------------------------------------------------


@router.get("/api/v1/providers", response_model=list[ProviderOut])
async def list_providers(services: ServicesDep) -> list[ProviderOut]:
    return [ProviderOut.from_record(r) for r in await services.providers.list()]


@router.post("/api/v1/providers", response_model=ProviderOut, status_code=201)
async def create_provider(body: ProviderCreate, services: ServicesDep) -> ProviderOut:
    return ProviderOut.from_record(await services.providers.create(body.to_input()))


@router.put("/api/v1/providers/{provider_id}", response_model=ProviderOut)
async def update_provider(
    provider_id: str, body: ProviderUpdate, services: ServicesDep
) -> ProviderOut:
    record = await services.providers.update(
        provider_id, body.to_input(), clear_api_key=body.clear_api_key
    )
    return ProviderOut.from_record(record)


@router.delete("/api/v1/providers/{provider_id}", status_code=204)
async def delete_provider(provider_id: str, services: ServicesDep) -> Response:
    await services.providers.delete(provider_id)
    return Response(status_code=204)


@router.post("/api/v1/providers/{provider_id}/test", response_model=ConnectionTestOut)
async def test_provider(provider_id: str, services: ServicesDep) -> ConnectionTestOut:
    result = await services.providers.test(provider_id)
    return ConnectionTestOut(ok=result.ok, latency_ms=result.latency_ms, message=result.message)
