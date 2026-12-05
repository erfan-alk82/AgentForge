"""HTTP routes. Handlers stay thin; logic lives in services."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import StreamingResponse

from agentforge import __version__
from agentforge.api.schemas import (
    ApprovalDecision,
    ApprovalOut,
    ConnectionTestOut,
    HealthResponse,
    ProviderCreate,
    ProviderOut,
    ProviderUpdate,
    RunCreate,
    RunEventOut,
    RunOut,
    StatusResponse,
)
from agentforge.api.sse import stream_run_events
from agentforge.models import ApprovalStatus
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
        in_container=services.settings.in_container,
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


# -- runs ------------------------------------------------------------------


@router.get("/api/v1/runs", response_model=list[RunOut])
async def list_runs(services: ServicesDep) -> list[RunOut]:
    return [RunOut.from_record(r) for r in await services.storage.list_runs()]


@router.post("/api/v1/runs", response_model=RunOut, status_code=201)
async def create_run(body: RunCreate, services: ServicesDep) -> RunOut:
    run = await services.runs.start(body.task, body.provider_id, body.workspace or None)
    return RunOut.from_record(run)


@router.get("/api/v1/runs/{run_id}", response_model=RunOut)
async def get_run(run_id: str, services: ServicesDep) -> RunOut:
    return RunOut.from_record(await services.runs.get(run_id))


@router.post("/api/v1/runs/{run_id}/cancel", response_model=RunOut)
async def cancel_run(run_id: str, services: ServicesDep) -> RunOut:
    return RunOut.from_record(await services.runs.cancel(run_id))


@router.get("/api/v1/runs/{run_id}/events")
async def run_events(
    run_id: str,
    services: ServicesDep,
    after: Annotated[int, Query(ge=0)] = 0,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    await services.runs.get(run_id)
    if last_event_id and last_event_id.isdigit():
        after = max(after, int(last_event_id))
    return StreamingResponse(
        stream_run_events(services.runs, services.storage, run_id, after),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/v1/runs/{run_id}/events.json", response_model=list[RunEventOut])
async def run_events_json(run_id: str, services: ServicesDep) -> list[RunEventOut]:
    await services.runs.get(run_id)
    events = await services.storage.list_events(run_id)
    return [RunEventOut(**e.model_dump(exclude={"run_id"})) for e in events]


# -- approvals ---------------------------------------------------------------


@router.get("/api/v1/approvals", response_model=list[ApprovalOut])
async def list_approvals(
    services: ServicesDep, status: ApprovalStatus | None = None
) -> list[ApprovalOut]:
    return [ApprovalOut.from_record(a) for a in await services.storage.list_approvals(status)]


@router.post("/api/v1/approvals/{approval_id}", response_model=ApprovalOut)
async def decide_approval(
    approval_id: str, body: ApprovalDecision, services: ServicesDep
) -> ApprovalOut:
    approval = await services.runs.decide(
        approval_id, approve=body.decision == "approve", reason=body.reason
    )
    return ApprovalOut.from_record(approval)
