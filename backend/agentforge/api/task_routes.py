"""The project task tracker."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from agentforge.acceptance import REJECTED, TEST_TASK_TITLE
from agentforge.api.auth_routes import caller
from agentforge.api.routes import start_run
from agentforge.api.schemas import RunCreate
from agentforge.identity import actor_name, project_for_new_rows
from agentforge.models import AgentRole, ModelTier, RunMode, TaskRecord
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
LOCAL_HOLDER = "local"
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TaskIn(BaseModel):
    spec_id: str = Field(min_length=1, max_length=64)
    title: Title
    detail: str = Field(default="", max_length=2000)
    depends_on: list[str] = Field(default_factory=list, max_length=20)


class TaskUpdate(BaseModel):
    agent_id: str | None = Field(default=None, max_length=64)
    tier: ModelTier | None = None
    runner_id: str | None = Field(default=None, max_length=64)
    pr_url: str | None = Field(default=None, max_length=500, pattern=r"^(https://\S+)?$")
    done: bool | None = None


class ClaimIn(BaseModel):
    runner_id: str | None = Field(default=None, max_length=64)


class TaskOut(TaskRecord):
    ready: bool


async def _out(services: Services, task: TaskRecord) -> TaskOut:
    ready = await services.tracker.ready_ids(await services.tracker.list())
    return TaskOut(**task.model_dump(), ready=task.id in ready)


@router.get("/api/v1/tasks", response_model=list[TaskOut])
async def list_tasks(services: ServicesDep, ready: bool = False) -> list[TaskOut]:
    tasks = await services.tracker.list()
    offered = await services.tracker.ready_ids(tasks)
    return [
        TaskOut(**task.model_dump(), ready=task.id in offered)
        for task in tasks
        if not ready or task.id in offered
    ]


@router.post("/api/v1/tasks", response_model=TaskOut, status_code=201)
async def add_task(body: TaskIn, services: ServicesDep) -> TaskOut:
    task = await services.tracker.add(body.spec_id, body.title, body.detail, body.depends_on)
    return await _out(services, task)


@router.patch("/api/v1/tasks/{task_id}", response_model=TaskOut)
async def update_task(task_id: str, body: TaskUpdate, services: ServicesDep) -> TaskOut:
    task = await services.tracker.get(task_id)
    changes: dict[str, object] = body.model_dump(exclude_unset=True, exclude={"done"})
    changes = {name: value for name, value in changes.items() if value is not None}
    if "tier" in changes:
        changes["tier_reason"] = f"chosen by {actor_name() or 'you'}"
    if body.done is not None:
        changes["status"] = "done" if body.done else "todo"
    return await _out(services, await services.tracker.save(task, **changes))


@router.post("/api/v1/tasks/{task_id}/start", response_model=TaskOut)
async def start_task(task_id: str, services: ServicesDep) -> TaskOut:
    """Give a ready task to a worker: a team run that follows the approved spec."""
    current = await services.tracker.get(task_id)
    holder = _holder(services, current.runner_id)
    task = await services.tracker.claim(task_id, holder, start=True)
    try:
        started = await run_task(services, task, previous=current.run_id)
    except BaseException:
        await services.tracker.release(task.model_copy(update={"run_id": None}))
        raise
    return await _out(services, started)


@router.post("/api/v1/tasks/{task_id}/claim", response_model=TaskOut)
async def claim_task(task_id: str, body: ClaimIn, services: ServicesDep) -> TaskOut:
    """Hold a task for yourself or one of your runners. Call again to renew."""
    holder = _holder(services, body.runner_id)
    return await _out(services, await services.tracker.claim(task_id, holder))


@router.post("/api/v1/tasks/{task_id}/release", response_model=TaskOut)
async def release_task(task_id: str, services: ServicesDep) -> TaskOut:
    """Give up your claim; a project owner can release anyone's."""
    task = await services.tracker.get(task_id)
    mine = {actor_name() or LOCAL_HOLDER}
    mine |= {
        _runner_label(runner.name, runner.id)
        for runner in services.runner_hub.list(project_for_new_rows())
        if runner.user_id == caller().user_id
    }
    if task.claimed_by not in mine:
        await services.projects.require_role(caller(), project_for_new_rows(), "owner")
    return await _out(services, await services.tracker.release(task))


def _runner_label(name: str, runner_id: str) -> str:
    return f"{name} ({runner_id[:6]})"


def _holder(services: Services, runner_id: str | None) -> str:
    if runner_id is None:
        return actor_name() or LOCAL_HOLDER
    device = services.runner_hub.require_mine(runner_id, caller().user_id, project_for_new_rows())
    return _runner_label(device.name, device.id)


async def run_task(
    services: Services, task: TaskRecord, *, previous: str | None = None
) -> TaskRecord:
    spec = await services.specs.require_approved(task.spec_id)
    text = (
        f"Do one task of the approved specification in {spec.path}. Read it first.\n\n"
        f"Task: {task.title}\n{task.detail}"
    )
    if previous is not None:
        last = await services.storage.get_run(previous)
        if last is not None and last.error and last.error.startswith(REJECTED):
            text += f"\n\nAn earlier attempt was rejected. {last.error}"
    first = spec.draft.tasks[0].title if spec.draft else None
    team = {AgentRole.EXECUTOR: task.agent_id} if task.agent_id else None
    body = RunCreate(
        task=text,
        provider_id=spec.provider_id,
        workspace=spec.workspace,
        mode=RunMode.TEAM,
        team=team,
        runner_id=task.runner_id,
    )
    run = await start_run(
        body,
        services,
        tier=task.tier,
        why=task.tier_reason,
        kind=task.kind,
        spec=spec,
        writes_tests=task.title == first == TEST_TASK_TITLE,
    )
    return await services.tracker.save(task, status="in_progress", run_id=run.id)
