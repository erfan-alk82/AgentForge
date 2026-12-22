"""The project task tracker."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from agentforge.api.routes import create_run
from agentforge.api.schemas import RunCreate
from agentforge.models import AgentRole, ModelTier, RunMode, TaskRecord
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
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
    if body.done is not None:
        changes["status"] = "done" if body.done else "todo"
    return await _out(services, await services.tracker.save(task, **changes))


@router.post("/api/v1/tasks/{task_id}/start", response_model=TaskOut)
async def start_task(task_id: str, services: ServicesDep) -> TaskOut:
    """Give a ready task to a worker: a team run that follows the approved spec."""
    task = await services.tracker.require_ready(task_id)
    return await _out(services, await run_task(services, task))


async def run_task(services: Services, task: TaskRecord) -> TaskRecord:
    spec = await services.specs.require_approved(task.spec_id)
    text = (
        f"Do one task of the approved specification in {spec.path}. Read it first.\n\n"
        f"Task: {task.title}\n{task.detail}"
    )
    team = {AgentRole.EXECUTOR: task.agent_id} if task.agent_id else None
    body = RunCreate(
        task=text,
        provider_id=spec.provider_id,
        workspace=spec.workspace,
        mode=RunMode.TEAM,
        team=team,
        runner_id=task.runner_id,
    )
    run = await create_run(body, services)
    return await services.tracker.save(task, status="in_progress", run_id=run.id)
