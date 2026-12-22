"""Registering device runners, and the calls a runner makes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from agentforge.api.auth_middleware import RUNNER_PREFIX, bearer_token
from agentforge.api.auth_routes import caller
from agentforge.errors import AppError
from agentforge.identity import current_scope, project_for_new_rows
from agentforge.runners import MAX_OUTPUT_CHARS, Runner
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


class RunnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    system: str = Field(default="", max_length=200, description="The device's OS and shell.")


class RunnerOut(BaseModel):
    id: str
    name: str
    system: str
    mine: bool
    online: bool


class RegisteredOut(RunnerOut):
    token: str = Field(description="For this runner only. Shown once.")


class JobsOut(BaseModel):
    job: dict[str, Any] | None


class ResultIn(BaseModel):
    ok: bool
    output: str | None = Field(default=None, max_length=MAX_OUTPUT_CHARS)


def _out(services: Services, runner: Runner) -> RunnerOut:
    return RunnerOut(
        id=runner.id,
        name=runner.name,
        system=runner.system,
        mine=runner.user_id == caller().user_id,
        online=services.runner_hub.online(runner),
    )


def this_runner(request: Request, services: ServicesDep) -> Runner:
    return services.runner_hub.authenticate(bearer_token(request))


RunnerDep = Annotated[Runner, Depends(this_runner)]


@router.get("/api/v1/runners", response_model=list[RunnerOut])
async def list_runners(services: ServicesDep) -> list[RunnerOut]:
    return [_out(services, r) for r in services.runner_hub.list(project_for_new_rows())]


@router.post("/api/v1/runners", response_model=RegisteredOut, status_code=201)
async def register_runner(body: RunnerIn, services: ServicesDep) -> RegisteredOut:
    runner, token = services.runner_hub.register(
        caller().user_id, project_for_new_rows(), body.name, body.system
    )
    return RegisteredOut(**_out(services, runner).model_dump(), token=token)


@router.delete("/api/v1/runners/{runner_id}", status_code=204)
async def remove_runner(runner_id: str, services: ServicesDep) -> Response:
    runner = services.runner_hub.get(runner_id)
    scope = current_scope.get()
    if scope is None or runner.project_id != scope.project_id:
        raise AppError("runner_not_found", "Runner not found.", status_code=404)
    if runner.user_id != caller().user_id and not scope.at_least("owner"):
        raise AppError("runner_not_yours", "Only its owner can remove it.", status_code=403)
    services.runner_hub.remove(runner_id)
    return Response(status_code=204)


@router.get(f"{RUNNER_PREFIX}/jobs", response_model=JobsOut)
async def next_job(runner: RunnerDep, services: ServicesDep) -> JobsOut:
    """Waits a while for work. Ask again when the answer is empty."""
    return JobsOut(job=await services.runner_hub.next_job(runner))


@router.post(f"{RUNNER_PREFIX}/jobs/{{job_id}}", status_code=204)
async def job_result(
    job_id: str, body: ResultIn, runner: RunnerDep, services: ServicesDep
) -> Response:
    services.runner_hub.finish(runner, job_id, body.ok, body.output)
    return Response(status_code=204)


@router.delete(RUNNER_PREFIX, status_code=204)
async def disconnect(runner: RunnerDep, services: ServicesDep) -> Response:
    services.runner_hub.remove(runner.id)
    return Response(status_code=204)
