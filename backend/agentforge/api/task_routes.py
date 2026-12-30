"""The project task tracker."""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, StringConstraints

from agentforge import pull_requests, repos, task_source, task_worktrees
from agentforge.acceptance import REJECTED, TEST_TASK_TITLE
from agentforge.api.auth_routes import caller
from agentforge.api.routes import start_run
from agentforge.api.schemas import RunCreate
from agentforge.errors import ConflictError
from agentforge.identity import actor_name, project_for_new_rows
from agentforge.issues import IssueRef
from agentforge.models import AgentRole, CiSummary, ModelTier, RunMode, TaskRecord
from agentforge.services import Services, get_services
from agentforge.specs import slug

router = APIRouter()
logger = logging.getLogger(__name__)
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
    # The checks of its pull request, when they are watched.
    ci: CiSummary | None = None


Repo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=141)]
Branch = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class PullPreviewIn(BaseModel):
    # Left out: read from the workspace's origin remote and the project's defaults.
    repo: Repo | None = None
    head: Branch | None = None
    base: Branch | None = None


class PullPreviewOut(BaseModel):
    repo: str
    head: str
    base: str
    title: str
    body: str
    digest: str
    # The open pull request that would be updated, if any.
    number: int | None
    url: str | None


class PullPublishIn(BaseModel):
    repo: Repo
    head: Branch
    base: Branch
    # Of the preview the person read and approved.
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class PullOut(BaseModel):
    number: int
    url: str
    updated: bool


async def _out(services: Services, task: TaskRecord) -> TaskOut:
    ready = await services.tracker.ready_ids(await services.tracker.list())
    ci = (await _watched(services)).get(task.pr_url)
    return TaskOut(**task.model_dump(), ready=task.id in ready, ci=ci)


async def _watched(services: Services) -> dict[str, CiSummary]:
    found = await services.storage.list_ci_watches()
    return {watch.url: CiSummary(**watch.model_dump()) for watch in found}


@router.get("/api/v1/tasks", response_model=list[TaskOut])
async def list_tasks(services: ServicesDep, ready: bool = False) -> list[TaskOut]:
    tasks = await services.tracker.list()
    offered = await services.tracker.ready_ids(tasks)
    watched = await _watched(services)
    return [
        TaskOut(**task.model_dump(), ready=task.id in offered, ci=watched.get(task.pr_url))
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
    async with task_worktrees.STARTING:
        current = await services.tracker.get(task_id)
        await task_worktrees.refuse_overlap(services, current)
        holder = _holder(services, current.runner_id)
        task = await services.tracker.claim(task_id, holder, start=True)
        try:
            started = await run_task(services, task, previous=current.run_id)
        except BaseException:
            # As stored: opening the worktree may have recorded it.
            stored = await services.storage.get_task(task_id) or task
            await services.tracker.release(stored.model_copy(update={"run_id": None}))
            raise
    return await _out(services, started)


@router.delete("/api/v1/tasks/{task_id}/worktree", response_model=TaskOut)
async def remove_worktree(task_id: str, services: ServicesDep, force: bool = False) -> TaskOut:
    """Discard a task's worktree. Losing uncommitted or unpushed work takes the owner's OK."""
    task = await services.tracker.get(task_id)
    if force:
        await services.projects.require_role(caller(), project_for_new_rows(), "owner")
    await task_worktrees.discard(services, task, force=force)
    return await _out(services, await services.tracker.get(task_id))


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


@router.post("/api/v1/tasks/{task_id}/pull-request/preview", response_model=PullPreviewOut)
async def preview_pull_request(
    task_id: str, body: PullPreviewIn, services: ServicesDep
) -> PullPreviewOut:
    """The exact pull request a confirmation would send. Changes nothing."""
    found = await pull_requests.preview(services, task_id, **body.model_dump())
    return PullPreviewOut(**asdict(found), digest=found.digest)


@router.post("/api/v1/tasks/{task_id}/pull-request", response_model=PullOut)
async def publish_pull_request(
    task_id: str, body: PullPublishIn, services: ServicesDep, request: Request
) -> PullOut:
    """The person's approval: open or update the pull request they previewed."""
    found, number, url = await pull_requests.publish(services, task_id, **body.model_dump())
    try:
        await request.app.state.ci.watch(task_id, found, number, url)
    except Exception:  # the pull request is open either way
        logger.exception("Could not start watching the checks of %s", url)
    return PullOut(number=number, url=url, updated=found.number is not None)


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
    if not task.spec_id:
        return await _run_issue_task(services, task)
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
    project = await services.storage.get_project(spec.project_id)
    granularity = project.pr_granularity if project else "task"
    connected = await repos.load(services.storage, spec.project_id)
    rules = connected.effective_in(spec.workspace)
    branch = pull_requests.branch_name(granularity, spec, task, rules)
    worktree = await task_worktrees.open_for(services, task, spec.workspace, branch)
    run = await start_run(
        body,
        services,
        tier=task.tier,
        why=task.tier_reason,
        kind=task.kind,
        spec=spec,
        writes_tests=task.title == first == TEST_TASK_TITLE,
        publish_branch=branch,
        worktree=worktree,
    )
    # Every attempt counts towards what the pull request says the task cost.
    key = pull_requests.task_runs_key(task.id)
    saved = await services.storage.get_setting(key)
    earlier = list(saved.get("runs", [])) if saved else ([previous] if previous else [])
    # A task from before this was recorded may have attempts nobody listed.
    complete = bool(saved and saved.get("complete")) or previous is None
    runs = [*earlier, run.id]
    await services.storage.set_setting(key, {"runs": runs, "complete": complete})
    current = await services.storage.get_task(task.id) or task
    return await services.tracker.save(current, status="in_progress", run_id=run.id)


async def _run_issue_task(services: Services, task: TaskRecord) -> TaskRecord:
    """A task from an issue, without a specification: a team run in its own worktree (#204)."""
    source = await task_source.quick(services.storage, task.id)
    if source is None:
        raise ConflictError("task_source_gone", "The issue of this task is not known any more.")
    body = RunCreate(
        task=f"Resolve GitHub issue {source.repo}#{source.number}. The issue is attached.",
        issues=[IssueRef(repo=source.repo, number=source.number)],
        provider_id=source.provider_id,
        workspace=source.workspace,
        mode=RunMode.TEAM,
        team={AgentRole.EXECUTOR: task.agent_id} if task.agent_id else None,
        runner_id=task.runner_id,
    )
    connected = await repos.load(services.storage, task.project_id)
    rules = connected.effective_in(source.workspace)
    branch = rules.branch(slug(task.title), task.id[:6])
    worktree = await task_worktrees.open_for(services, task, source.workspace, branch)
    run = await start_run(
        body,
        services,
        tier=task.tier,
        why=task.tier_reason,
        publish_branch=branch,
        worktree=worktree,
    )
    current = await services.storage.get_task(task.id) or task
    return await services.tracker.save(current, status="in_progress", run_id=run.id)
