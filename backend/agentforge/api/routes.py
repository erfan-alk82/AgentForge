"""HTTP routes. Handlers stay thin; logic lives in services."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import StreamingResponse

from agentforge import __version__, pausing, product_owner, repos
from agentforge.agent import continuation, process_tree
from agentforge.agent.continuation import Overrides
from agentforge.agent.permissions import strictest
from agentforge.agent.tools import TOOLS
from agentforge.agent.workers import NATIVE, SPECS, WorkerSpec, installed
from agentforge.api.auth_routes import caller
from agentforge.api.schemas import (
    AgentIn,
    AgentOut,
    AgentTestIn,
    AgentTestOut,
    ApprovalDecision,
    ApprovalOut,
    BatchDecision,
    BatchResultOut,
    ConnectionTestOut,
    ContinuationOut,
    ContinuationStep,
    ContinueIn,
    DirectoryEntryOut,
    DirectoryListingOut,
    GitHubConnect,
    GitHubStatus,
    HealthResponse,
    InboxItemOut,
    ProviderCreate,
    ProviderHealthOut,
    ProviderOut,
    ProviderUpdate,
    RunCreate,
    RunEventOut,
    RunOut,
    SharingIn,
    StatusResponse,
    TeamOut,
    ToolOut,
    WorkerOut,
    WorkspaceCreate,
    WorkspaceOut,
    WorkspaceRename,
)
from agentforge.api.sse import shared_event, stream_project_events, stream_run_events
from agentforge.approval_inbox import decide_many, pending_items
from agentforge.context import build_context, load_context_runs
from agentforge.errors import AppError, ConflictError
from agentforge.identity import current_scope, project_for_new_rows, scoped_key
from agentforge.memory.tools import MEMORY_TOOL_INFO
from agentforge.models import ApprovalStatus, ModelTier, Permissions, RunMode, SpecRecord
from agentforge.pausing import PausePolicy
from agentforge.providers.litellm_adapter import litellm_available
from agentforge.services import Services, get_services
from agentforge.task_files import check_files, decode_uploads, files_brief, save_uploads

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
        workspace_roots=[str(root) for root in services.workspaces.roots],
        litellm_available=litellm_available(),
        database="postgresql" if services.settings.database_url.strip() else "sqlite",
        command_sandbox="none",
        command_cleanup=process_tree.method(),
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


@router.put("/api/v1/providers/{provider_id}/sharing", response_model=ProviderOut)
async def share_provider(provider_id: str, body: SharingIn, services: ServicesDep) -> ProviderOut:
    """Choose the projects that may use this key. Only its owner can."""
    mine = {p.id for p, _ in await services.projects.list_for(caller())}
    if not set(body.project_ids) <= mine:
        raise AppError("invalid_project", "Share only with projects you are in.")
    return ProviderOut.from_record(await services.providers.share(provider_id, body.project_ids))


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
    saved = await services.storage.checkpointed_run_ids()
    return [RunOut.from_record(r, r.id in saved) for r in await services.storage.list_runs()]


@router.post("/api/v1/runs", response_model=RunOut, status_code=201)
async def create_run(body: RunCreate, services: ServicesDep) -> RunOut:
    return await start_run(body, services)


async def start_run(
    body: RunCreate,
    services: Services,
    *,
    tier: ModelTier = "default",
    why: str = "",
    kind: str = "",
    spec: SpecRecord | None = None,
    writes_tests: bool = False,
    publish_branch: str | None = None,
    worktree: Path | None = None,
    extra_context: str = "",
    always_ask: bool = False,
) -> RunOut:
    """Start a task. A tracked task asks a model tier of its executors, and says why.

    A task for an approved spec is held to its acceptance tests and diff (ADR 0033).
    """
    parent = await services.runs.get(body.parent_run_id) if body.parent_run_id else None
    if parent is not None and not parent.status.is_terminal:
        raise ConflictError("parent_active", "Wait for the run to finish before continuing it.")
    # A continuation works in the same folder unless another one is chosen.
    raw_path = body.workspace or (parent.workspace if parent and not body.workspace_id else None)
    root, workspace = await services.workspaces.resolve_for_run(body.workspace_id, raw_path)
    # What the linked repository asks for, where this task says nothing itself (#202).
    connected = await repos.load(services.storage, project_for_new_rows())
    linked = connected.effective_in(workspace.path if workspace else str(root))
    if tier == "default" and linked.model_tier:
        tier, why = linked.model_tier, why or "The repository's setting."
    lineup = None
    if body.mode is RunMode.TEAM and not body.team:
        wanted = body.workflow_id or linked.workflow_id
        lineup = await services.workflows.resolve(wanted, body.provider_id)
    if lineup is None:
        team = {role.value: agent for role, agent in (body.team or {}).items()}
        agent_id = body.agent_id or (linked.agent_id if body.mode is RunMode.SINGLE else None)
        lineup = await services.agents.resolve(body.mode, body.provider_id, agent_id, team)
    lineup = await services.agents.retier(lineup, tier, body.provider_id, why)
    permissions = await _run_permissions(services, body.permissions)
    external = _external_worker(services, body, permissions)
    mode = body.mode
    project = await services.storage.get_project(project_for_new_rows())
    if project is not None and project.product_owner_agent_id:
        lineup = await product_owner.lead(services.agents, project, lineup, body.provider_id)
        mode = RunMode.TEAM
        if project.po_ask_level == "ask_first":
            permissions = strictest(permissions, Permissions())
    if external is not None and mode is RunMode.TEAM:
        raise AppError("worker_single_only", "An external worker takes a single-agent task.")
    device = None
    if body.runner_id:
        if body.files or body.uploads:
            raise AppError("runner_files", "Put the files in the runner's folder instead.")
        device = services.runner_hub.require_mine(
            body.runner_id, caller().user_id, project_for_new_rows()
        )
        # Nothing runs or changes on a person's own computer without their yes.
        permissions = strictest(permissions, Permissions())
    skills = await services.skills.get_many(list(dict.fromkeys(body.skills)))
    # Validate everything before writing uploads into the workspace.
    picked = check_files(root, body.files)
    uploads = decode_uploads([(u.name, u.content_base64) for u in body.uploads])
    files = picked + [p for p in await save_uploads(root, uploads) if p not in picked]
    context_ids = ([parent.id] if parent else []) + [
        i for i in body.context_run_ids if not parent or i != parent.id
    ]
    context_runs = await load_context_runs(services.storage, context_ids)
    issue_text, attached = await services.issues.brief(body.issues)
    context = "\n\n".join(
        part
        for part in (
            build_context(context_runs, continues=parent),
            await files_brief(root, files),
            issue_text,
            extra_context,
        )
        if part
    )
    if device is not None:
        note = (
            f"Your file and command tools work on the user's device '{device.name}' "
            f"({device.system}), in its own copy of the project."
        )
        context = f"{context}\n\n{note}".strip()
    run = await services.runs.start(
        body.task,
        lineup,
        root,
        mode,
        provider_id=body.provider_id,
        context=context,
        parent_run_id=parent.id if parent else None,
        context_run_ids=[r.id for r in context_runs],
        skills=skills,
        kind=kind,
        files=files,
        permissions=permissions,
        runner_id=device.id if device else None,
        spec=spec,
        writes_tests=writes_tests,
        publish_branch=publish_branch,
        worktree=worktree,
        external=external,
        private_source=any(a.private for a in attached),
        always_ask=always_ask,
    )
    if attached:
        await services.issues.remember(run.id, attached)
    if workspace is not None:
        await services.workspaces.mark_used(workspace.id)
    return RunOut.from_record(run)


def _external_worker(
    services: Services, body: RunCreate, permissions: Permissions
) -> WorkerSpec | None:
    """The CLI a task asked for, when it may be used. None: the native loop."""
    if body.worker == NATIVE:
        return None
    spec = SPECS.get(body.worker)
    if spec is None or spec.id not in services.settings.external_workers:
        raise AppError("worker_unavailable", "That worker is not enabled on this server.")
    scope = current_scope.get()
    if scope is not None and not scope.at_least("owner"):
        raise AppError("forbidden", "Only a project owner uses external workers.", status_code=403)
    if body.runner_id:
        raise AppError("worker_on_device", "External workers don't run on device runners.")
    if permissions.files == "off" or permissions.commands == "off":
        raise AppError(
            "worker_not_allowed",
            "An external worker edits files and runs commands, which this task has turned off.",
        )
    return spec


@router.get("/api/v1/workers", response_model=list[WorkerOut])
async def list_workers(services: ServicesDep) -> list[WorkerOut]:
    """External workers, and what each one needs."""
    return [
        WorkerOut(
            id=spec.id,
            label=spec.label,
            enabled=spec.id in services.settings.external_workers,
            installed=installed(spec),
            requires=spec.requires,
        )
        for spec in SPECS.values()
    ]


@router.get("/api/v1/runs/{run_id}", response_model=RunOut)
async def get_run(run_id: str, services: ServicesDep) -> RunOut:
    run = await services.runs.get(run_id)
    return RunOut.from_record(run, await services.storage.get_checkpoint(run_id) is not None)


@router.get("/api/v1/runs/{run_id}/continuation", response_model=ContinuationOut)
async def continuation_preview(run_id: str, services: ServicesDep) -> ContinuationOut:
    """What continuing would do: what is kept, what runs again, and what changed."""
    run = await services.runs.get(run_id)
    blocked = await services.runs.why_not_resumable(run)
    saved = await services.storage.get_checkpoint(run_id)
    finished = set((saved[1].get("outputs") or {}) if saved else {})
    events = await services.storage.list_events(run_id)
    stopped = set(continuation.unfinished_nodes(events, finished))
    changed = await services.runs.changed_since_stop(run) if blocked is None else None
    steps = []
    for agent in run.agents:
        node = agent.node_id or str(agent.role)
        state: Literal["finished", "stopped", "pending"] = (
            "finished" if node in finished else "stopped" if node in stopped else "pending"
        )
        if run.mode is RunMode.SINGLE and blocked is None:
            state = "stopped"
        steps.append(ContinuationStep(node=node, name=agent.name, state=state))
    return ContinuationOut(
        can_continue=blocked is None,
        why_not=blocked[1] if blocked else None,
        error_code=run.error_code,
        error=run.error,
        suggestion=continuation.suggestion(run.error_code),
        steps=steps,
        changed_files=(changed or [])[: continuation.MAX_CHANGED_SHOWN],
        changed_count=len(changed or []),
        folder_checked=changed is not None,
    )


@router.post("/api/v1/runs/{run_id}/resume", response_model=RunOut)
async def resume_run(run_id: str, services: ServicesDep, body: ContinueIn | None = None) -> RunOut:
    """Continue a stopped task after its last finished step, optionally with changes."""
    body = body or ContinueIn()
    run = await services.runs.get(run_id)
    if blocked := await services.runs.why_not_resumable(run):
        raise ConflictError(*blocked)
    saved = await services.storage.get_checkpoint(run_id)
    assert saved is not None  # why_not_resumable checked it
    setup, state = saved
    nodes: frozenset[str] | None = None
    if body.scope == "failing":
        events = await services.storage.list_events(run_id)
        nodes = frozenset(continuation.unfinished_nodes(events, state.get("outputs") or {}))
    agents = run.agents
    changes: dict[str, object] = {}
    if body.provider_id:
        provider = await services.providers.get(body.provider_id)
        update = {
            "provider_id": provider.id,
            "provider_name": provider.name,
            "model": provider.model,
            "selection": "",
            "tier": "default",
        }
        agents = [
            agent.model_copy(update=update) if nodes is None or agent.node_id in nodes else agent
            for agent in agents
        ]
        changes.update(provider_name=provider.name, model=provider.model)
    if body.max_steps:
        changes["max_steps"] = body.max_steps
    instruction = body.instruction.strip()
    if instruction:
        changes["instruction"] = instruction
    lineup = await services.agents.restore(agents, run.edges, bool(setup.get("delegation", False)))
    permissions = None
    if body.permissions is not None:
        permissions = await _run_permissions(services, body.permissions)
    overrides = Overrides(
        provider_id=body.provider_id if nodes is None else None,
        nodes=nodes,
        max_steps=body.max_steps,
        instruction=instruction,
        permissions=permissions,
        accept_changes=body.accept_changes,
        changes=changes,
    )
    resumed = await services.runs.resume(run_id, product_owner.restrict(lineup), overrides)
    return RunOut.from_record(resumed)


@router.post("/api/v1/runs/{run_id}/pause", response_model=RunOut)
async def pause_run(run_id: str, services: ServicesDep) -> RunOut:
    """Pause a running task after its current step."""
    return RunOut.from_record(await services.runs.pause(run_id), True)


@router.get("/api/v1/settings/pause", response_model=PausePolicy)
async def get_pause_policy(services: ServicesDep) -> PausePolicy:
    return await pausing.policy(services.storage)


@router.put("/api/v1/settings/pause", response_model=PausePolicy)
async def set_pause_policy(body: PausePolicy, services: ServicesDep) -> PausePolicy:
    await services.storage.set_setting(scoped_key(pausing.SETTING), body.model_dump())
    return body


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
    run = await services.runs.get(run_id)
    if last_event_id and last_event_id.isdigit():
        after = max(after, int(last_event_id))
    return StreamingResponse(
        stream_run_events(
            services.runs,
            services.storage,
            run_id,
            after,
            full=await services.projects.sees_transcript(run),
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/v1/runs/{run_id}/events.json", response_model=list[RunEventOut])
async def run_events_json(
    run_id: str, services: ServicesDep, after: Annotated[int, Query(ge=0)] = 0
) -> list[RunEventOut]:
    """A run's events; `after` returns only those newer than that sequence number."""
    run = await services.runs.get(run_id)
    events = await services.storage.list_events(run_id, after)
    if not await services.projects.sees_transcript(run):
        events = [e for e in events if shared_event(e.type)]
    return [RunEventOut(**e.model_dump(exclude={"run_id"})) for e in events]


async def _run_permissions(services: Services, requested: Permissions | None) -> Permissions:
    """The project's defaults, or the task's own; only an owner may loosen them."""
    defaults = await _default_permissions(services)
    if requested is None:
        return defaults
    scope = current_scope.get()
    if scope is None or scope.at_least("owner"):
        return requested
    return strictest(requested, defaults)


@router.get("/api/v1/events")
async def project_events(
    services: ServicesDep,
    after: Annotated[int | None, Query(ge=0)] = None,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """Live changes in your project. `after` or Last-Event-ID resumes without a gap."""
    if last_event_id and last_event_id.isdigit():
        after = int(last_event_id)
    return StreamingResponse(
        stream_project_events(services.storage, project_for_new_rows(), after),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# -- approvals ---------------------------------------------------------------


@router.get("/api/v1/approvals", response_model=list[ApprovalOut])
async def list_approvals(
    services: ServicesDep, status: ApprovalStatus | None = None
) -> list[ApprovalOut]:
    return [ApprovalOut.from_record(a) for a in await services.storage.list_approvals(status)]


@router.get("/api/v1/approvals/inbox", response_model=list[InboxItemOut])
async def approval_inbox(services: ServicesDep) -> list[InboxItemOut]:
    """Every pending approval across tasks, oldest first, with its preview and agent."""
    return [InboxItemOut.from_item(i) for i in await pending_items(services.storage)]


@router.post("/api/v1/approvals/batch", response_model=list[BatchResultOut])
async def decide_approvals(body: BatchDecision, services: ServicesDep) -> list[BatchResultOut]:
    """Decide the listed approvals one by one; each gets its own result."""
    results = await decide_many(
        services.runs, body.approval_ids, approve=body.decision == "approve", reason=body.reason
    )
    return [BatchResultOut(**vars(r)) for r in results]


@router.post("/api/v1/approvals/{approval_id}", response_model=ApprovalOut)
async def decide_approval(
    approval_id: str, body: ApprovalDecision, services: ServicesDep
) -> ApprovalOut:
    approval = await services.runs.decide(
        approval_id, approve=body.decision == "approve", reason=body.reason
    )
    return ApprovalOut.from_record(approval)


# -- settings -------------------------------------------------------------------

PERMISSIONS_SETTING = "permissions"


async def _default_permissions(services: Services) -> Permissions:
    stored = await services.storage.get_setting(scoped_key(PERMISSIONS_SETTING))
    return Permissions.model_validate(stored) if isinstance(stored, dict) else Permissions()


@router.get("/api/v1/settings/permissions", response_model=Permissions)
async def get_permissions(services: ServicesDep) -> Permissions:
    return await _default_permissions(services)


@router.put("/api/v1/settings/permissions", response_model=Permissions)
async def set_permissions(body: Permissions, services: ServicesDep) -> Permissions:
    await services.storage.set_setting(scoped_key(PERMISSIONS_SETTING), body.model_dump())
    return body


# -- workspaces --------------------------------------------------------------


async def _default_path(services: Services) -> str:
    try:
        return (await services.workspaces.default()).path
    except AppError as exc:
        if exc.code != "no_workspace":
            raise
        return ""


@router.get("/api/v1/workspaces", response_model=list[WorkspaceOut])
async def list_workspaces(services: ServicesDep) -> list[WorkspaceOut]:
    default = await _default_path(services)
    return [WorkspaceOut.from_record(w, default) for w in await services.workspaces.list()]


@router.post("/api/v1/workspaces", response_model=WorkspaceOut, status_code=201)
async def create_workspace(body: WorkspaceCreate, services: ServicesDep) -> WorkspaceOut:
    record = await services.workspaces.create(
        body.name, body.path, create_folder=body.create_folder
    )
    return WorkspaceOut.from_record(record, await _default_path(services))


@router.patch("/api/v1/workspaces/{workspace_id}", response_model=WorkspaceOut)
async def rename_workspace(
    workspace_id: str, body: WorkspaceRename, services: ServicesDep
) -> WorkspaceOut:
    record = await services.workspaces.rename(workspace_id, body.name)
    if body.is_default:
        await services.workspaces.set_default(workspace_id)
    return WorkspaceOut.from_record(record, await _default_path(services))


@router.delete("/api/v1/workspaces/{workspace_id}", status_code=204)
async def delete_workspace(workspace_id: str, services: ServicesDep) -> Response:
    await services.workspaces.delete(workspace_id)
    return Response(status_code=204)


@router.get("/api/v1/workspaces/browse", response_model=DirectoryListingOut)
async def browse_folders(
    services: ServicesDep, path: Annotated[str | None, Query(max_length=1000)] = None
) -> DirectoryListingOut:
    listing = await services.workspaces.browse(path)
    return DirectoryListingOut(
        path=listing.path,
        parent=listing.parent,
        directories=[DirectoryEntryOut(name=d.name, path=d.path) for d in listing.directories],
        truncated=listing.truncated,
    )


# -- provider health ------------------------------------------------------------


@router.get("/api/v1/provider-health", response_model=list[ProviderHealthOut])
async def provider_health(services: ServicesDep) -> list[ProviderHealthOut]:
    return await _health(services)


@router.post("/api/v1/provider-health/check", response_model=list[ProviderHealthOut])
async def check_provider_health(services: ServicesDep) -> list[ProviderHealthOut]:
    await services.health.check_all()
    return await _health(services)


async def _health(services: Services) -> list[ProviderHealthOut]:
    tracker = services.providers.health
    return [
        ProviderHealthOut(provider_id=p.id, **vars(tracker.get(p.id)))
        for p in await services.providers.list()
    ]


# -- agents and team ------------------------------------------------------------


@router.get("/api/v1/tools", response_model=list[ToolOut])
async def list_tools() -> list[ToolOut]:
    return [
        ToolOut(
            name=t.name,
            description=t.description,
            requires_approval=t.requires_approval,
            integration=t.integration,
        )
        for t in TOOLS
    ] + [
        # Not chosen per agent: every agent gets them (memory/tools.py).
        ToolOut(name=name, description=text, requires_approval=False, integration="memory")
        for name, text in MEMORY_TOOL_INFO
    ]


@router.get("/api/v1/agents", response_model=list[AgentOut])
async def list_agents(services: ServicesDep) -> list[AgentOut]:
    return [AgentOut.from_record(a) for a in await services.agents.list()]


@router.post("/api/v1/agents", response_model=AgentOut, status_code=201)
async def create_agent(body: AgentIn, services: ServicesDep) -> AgentOut:
    return AgentOut.from_record(await services.agents.create(body.to_input()))


@router.put("/api/v1/agents/{agent_id}", response_model=AgentOut)
async def update_agent(agent_id: str, body: AgentIn, services: ServicesDep) -> AgentOut:
    return AgentOut.from_record(await services.agents.update(agent_id, body.to_input()))


@router.post("/api/v1/agents/test", response_model=AgentTestOut)
async def test_agent_settings(body: AgentTestIn, services: ServicesDep) -> AgentTestOut:
    """Try a prompt with an agent's (possibly unsaved) model settings. No tools are offered."""
    result = await services.providers.try_prompt(
        body.provider_id, body.prompt, body.instructions, body.params
    )
    return AgentTestOut(**vars(result))


@router.delete("/api/v1/agents/{agent_id}", status_code=204)
async def delete_agent(agent_id: str, services: ServicesDep) -> Response:
    await services.agents.delete(agent_id)
    return Response(status_code=204)


@router.get("/api/v1/team", response_model=TeamOut)
async def get_team(services: ServicesDep) -> TeamOut:
    return TeamOut(**await services.agents.get_team())


@router.put("/api/v1/team", response_model=TeamOut)
async def set_team(body: TeamOut, services: ServicesDep) -> TeamOut:
    mapping = {role: agent for role, agent in body.model_dump().items() if agent}
    return TeamOut(**await services.agents.set_team(mapping))


# -- monitoring -------------------------------------------------------------------


@router.get("/api/v1/monitoring/summary")
async def monitoring_summary(services: ServicesDep) -> dict[str, Any]:
    return await services.monitoring.summary(services.runs.active_count)


@router.get("/api/v1/monitoring/routing")
async def monitoring_routing(services: ServicesDep) -> dict[str, Any]:
    """Success and cost per tier and kind of task; only the owner gets suggestions."""
    roles = await services.projects.roles_of(caller())
    return await services.monitoring.routing(suggest=roles.get(project_for_new_rows()) == "owner")


@router.get("/api/v1/monitoring/resources")
async def monitoring_resources(services: ServicesDep) -> dict[str, Any]:
    return await services.monitoring.resources(services.runs.active_count)


# -- integrations -----------------------------------------------------------------


@router.get("/api/v1/integrations/github", response_model=GitHubStatus)
async def github_status(services: ServicesDep) -> GitHubStatus:
    return GitHubStatus(**await services.github.status())


@router.put("/api/v1/integrations/github", response_model=GitHubStatus)
async def github_connect(body: GitHubConnect, services: ServicesDep) -> GitHubStatus:
    return GitHubStatus(**await services.github.connect(body.token.strip()))


@router.delete("/api/v1/integrations/github", status_code=204)
async def github_disconnect(services: ServicesDep) -> Response:
    await services.github.disconnect()
    return Response(status_code=204)
