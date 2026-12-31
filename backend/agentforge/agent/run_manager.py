"""Run lifecycle: start, stream events, pause for approvals, cancel."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, cast

from agentforge import pausing, repos, run_marks, run_permissions, step_commits
from agentforge.acceptance import REJECTED, SpecGate
from agentforge.agent import continuation
from agentforge.agent.checks import Checks, VerificationError
from agentforge.agent.continuation import Overrides
from agentforge.agent.escalation import Client, TierLadder
from agentforge.agent.graph import GraphWorkflow, PickReviewer, Stage
from agentforge.agent.loop import (
    AgentLoop,
    Decision,
    Emit,
    PauseRequested,
    RequestApproval,
    StepLimitError,
    UsageMeter,
    acting_agent,
)
from agentforge.agent.permissions import allowed
from agentforge.agent.policy import ActionRecord, Oversight
from agentforge.agent.roles import READ_ONLY_ROLES, Member
from agentforge.agent.scan import load_scanner
from agentforge.agent.search import load_engine
from agentforge.agent.telemetry import Metered, RunTelemetry
from agentforge.agent.tool_base import Tool
from agentforge.agent.tools import TOOLS, TOOLS_BY_NAME, available_tools
from agentforge.agent.turns import TurnMemory
from agentforge.agent.workers import ExternalWorker, WorkerSpec
from agentforge.agent.workspace import Workspace
from agentforge.agents_service import AgentService, Assignment, Lineup
from agentforge.budgets import RunSpend
from agentforge.config import Settings
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.github_service import GitHubService
from agentforge.identity import actor_name, current_principal, project_for_new_rows
from agentforge.issues import SETTING_PREFIX as ISSUES_PREFIX
from agentforge.mcp_service import McpService, McpToolkit
from agentforge.memory import MEMORY_GUIDE, MemoryService, brief
from agentforge.memory.extract import EXTRACT_AGENT, digest, suggest
from agentforge.memory.models import MemorySource, Recalled, SourceType
from agentforge.memory.pitfalls import PITFALL_AGENT, Pitfalls
from agentforge.memory.tools import decision_guard, memory_tools
from agentforge.models import (
    ApprovalRecord,
    ApprovalStatus,
    AuditEntry,
    CommandRule,
    ModelRequirements,
    ModelTier,
    Permissions,
    ProviderRecord,
    RunEvent,
    RunMode,
    RunRecord,
    RunStatus,
    SkillRecord,
    SpecRecord,
    utcnow,
)
from agentforge.projectmem import OutcomeRecorder, ensure_workspace, precheck_warnings
from agentforge.provider_service import ProviderService
from agentforge.providers import ProviderError, ToolCall, Usage
from agentforge.providers.base import ChatProvider
from agentforge.providers.compaction import OnCompact
from agentforge.quota import OnSwitch, switch_reason
from agentforge.runners import REMOTE_TOOL_NAMES, RunnerHub, remote_tool
from agentforge.skills_service import agent_skills_prompt, read_skill_tool, task_skills_brief
from agentforge.storage_contract import StorageBackend
from agentforge.task_worktrees import commit_work

logger = logging.getLogger(__name__)

# A suggestion call that takes longer is dropped; the run still completes.
EXTRACT_TIMEOUT_S = 90.0

MCP_ROLES = frozenset({"executor", "agent"})
TERMINAL_EVENTS = frozenset({"run.completed", "run.failed", "run.cancelled"})


class EventBus:
    """In-process fan-out of run events to live subscribers (SSE streams)."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[RunEvent]]] = defaultdict(set)

    def subscribe(self, run_id: str) -> asyncio.Queue[RunEvent]:
        queue: asyncio.Queue[RunEvent] = asyncio.Queue()
        self._subscribers[run_id].add(queue)
        return queue

    def unsubscribe(self, run_id: str, queue: asyncio.Queue[RunEvent]) -> None:
        subscribers = self._subscribers.get(run_id)
        if subscribers is None:
            return
        subscribers.discard(queue)
        if not subscribers:
            del self._subscribers[run_id]

    def publish(self, event: RunEvent) -> None:
        for queue in self._subscribers.get(event.run_id, ()):
            queue.put_nowait(event)


CREATE_PR = "github_create_pull_request"


class RunManager:
    def __init__(
        self,
        storage: StorageBackend,
        providers: ProviderService,
        settings: Settings,
        github: GitHubService | None = None,
        mcp: McpService | None = None,
        memory: MemoryService | None = None,
        runners: RunnerHub | None = None,
        agents: AgentService | None = None,
    ) -> None:
        # Resolves the next tier's model when work fails verification (ADR 0027).
        self._agents = agents
        self._runners = runners
        self._github = github
        self._mcp = mcp
        self._memory = memory
        # Repeated check failures, proposed as memory items (ADR 0036).
        self._pitfalls = Pitfalls(storage, memory) if memory is not None else None
        # MCP server processes started by each active run; stopped when it ends.
        self._toolkits: dict[str, McpToolkit] = {}
        self._storage = storage
        self._providers = providers
        self._settings = settings
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._roots: dict[str, Path] = {}  # where each active run works
        self._pause_requests: set[str] = set()
        self._pending: dict[str, asyncio.Future[Decision]] = {}
        self._waiting: defaultdict[str, int] = defaultdict(int)  # open approvals per run
        self._closing = False
        self.bus = EventBus()
        self.search_engine = load_engine(settings.search_engine)
        self.scanner = load_scanner(settings.search_engine)
        logger.info("Workspace search engine: %s", self.search_engine.name)

    # -- public API -------------------------------------------------------

    async def start(
        self,
        task: str,
        lineup: Lineup,
        root: Path,
        mode: RunMode = RunMode.SINGLE,
        *,
        provider_id: str | None = None,
        context: str = "",
        parent_run_id: str | None = None,
        context_run_ids: list[str] | None = None,
        skills: list[SkillRecord] | None = None,
        files: list[str] | None = None,
        permissions: Permissions | None = None,
        runner_id: str | None = None,
        verify: bool = True,
        kind: str = "",
        spec: SpecRecord | None = None,
        writes_tests: bool = False,
        publish_branch: str | None = None,
        worktree: Path | None = None,
        external: WorkerSpec | None = None,
        pause: bool = True,
        private_source: bool = False,
        always_ask: bool = False,
    ) -> RunRecord:
        """Start a run in `root` (already validated) with the resolved agents.

        A tracked task works in its `worktree` instead; the run still belongs to `root`,
        which is what memory and history go by.
        """
        assignments = lineup.assignments
        permissions = permissions or Permissions()
        run_id = uuid.uuid4().hex
        default_provider_id = provider_id or assignments[0].provider.id
        # A continuation of a task's run stays in that task's worktree, while it is there.
        work = worktree or await self._worktree_of(parent_run_id, root) or root
        crew = await self._crew(
            assignments,
            run_id,
            work,
            permissions,
            task,
            default_provider_id,
            runner_id,
            home=root,
        )
        if verify:
            crew = await self._with_checks(crew, runner_id, root)
        if spec is not None:
            private_source = private_source or await run_marks.private_spec(self._storage, spec.id)
        marks = await run_marks.inherit(
            self._storage,
            [parent_run_id, *(context_run_ids or [])],
            private=private_source,
            always_ask=always_ask,
        )
        crew = replace(crew, always_ask=marks.always_ask)
        if marks.private and crew.connected_repos is not None:
            crew = replace(crew, connected_repos=crew.connected_repos.for_private_source())
        if spec is not None:
            gate: SpecGate | None = await SpecGate.open(
                self._storage,
                spec,
                work,
                task,
                writes_tests=writes_tests,
                on_device=runner_id is not None,
                branch=publish_branch,
                in_worktree=work != root,
            )
        else:
            gate = await self._gate_of(parent_run_id, work, task, runner_id)
        if gate is not None:
            crew = _with_guard(crew, gate)
            publishing = _publish_brief(gate) if crew.github else ""
            context = "\n\n".join(p for p in (context, await gate.brief(), publishing) if p)
        # What the workspace remembers about this task, bounded and explained (memory/).
        recalled = await self._recall(root, task, files or [])
        guide = MEMORY_GUIDE if self._memory is not None else ""
        context = "\n\n".join(
            part
            for part in (context, task_skills_brief(skills or []), guide, brief(recalled))
            if part
        )
        now = utcnow()
        run = RunRecord(
            id=run_id,
            task=task,
            # The task's chosen model; individual agents may run on others (see `agents`).
            provider_id=default_provider_id,
            workspace=str(root),
            mode=mode,
            status=RunStatus.RUNNING,
            created_at=now,
            updated_at=now,
            agents=[a.snapshot() for a in assignments],
            parent_run_id=parent_run_id,
            context_run_ids=context_run_ids or [],
            workflow_id=lineup.workflow_id,
            workflow_name=lineup.workflow_name,
            skills=[skill.id for skill in skills or []],
            files=files or [],
            permissions=permissions,
            runner_id=runner_id,
            edges=[[source, target] for source, target in lineup.edges]
            if mode is RunMode.TEAM
            else [],
        )
        run = await self._storage.add_run(run)
        await run_marks.keep(self._storage, run.id, marks)
        if external is None:
            # What a resume needs besides the run record (ADR 0013).
            setup = {"context": context, "delegation": lineup.delegation, "kind": kind}
            if not pause:
                setup["pause"] = False
            await self._storage.save_checkpoint_setup(run.id, setup)
        self._launch(
            run, lineup, work, context, crew, recalled, kind=kind, gate=gate, external=external
        )
        return run

    async def why_not_resumable(self, run: RunRecord) -> tuple[str, str] | None:
        """(code, message) when a run can't continue from saved progress."""
        if run.status is RunStatus.COMPLETED:
            return "run_not_resumable", "This task finished. Use 'Continue this task' to follow up."
        if not run.status.is_terminal or run.id in self._tasks:
            return "run_not_resumable", "This task is still running."
        if await self._storage.get_checkpoint(run.id) is None:
            return "run_not_resumable", "This task has no saved progress; start it again."
        if run.runner_id:
            return "run_not_resumable", "A task on a device runner can't resume; start it again."
        home = Path(run.workspace)
        if not await asyncio.to_thread(home.is_dir):
            return "workspace_missing", "The task's folder no longer exists."
        if await self._worktree_of(run.id, home) is None:
            if (await self._gate_state(run.id)).get("worktree"):
                return "worktree_removed", "The task's worktree was removed."
        return None

    async def changed_since_stop(self, run: RunRecord) -> list[str] | None:
        """Files changed since the task stopped; None when that can't be told."""
        saved = await self._storage.get_checkpoint(run.id)
        before = (saved[1].get("stopped") or {}).get("files") if saved else None
        if before is None:
            return None
        home = Path(run.workspace)
        work = await self._worktree_of(run.id, home) or home
        after = await asyncio.to_thread(continuation.fingerprint, work)
        return None if after is None else continuation.changed_files(before, after)

    async def resume(
        self, run_id: str, lineup: Lineup, overrides: Overrides | None = None
    ) -> RunRecord:
        """Continue a stopped team run after its last finished step."""
        over = overrides or Overrides()
        run = await self.get(run_id)
        if reason := await self.why_not_resumable(run):
            raise ConflictError(*reason)
        saved = await self._storage.get_checkpoint(run_id)
        assert saved is not None  # why_not_resumable checked it
        setup, state = saved
        changed = await self.changed_since_stop(run)
        if changed and not over.accept_changes:
            names = ", ".join(changed[:5])
            raise ConflictError(
                "folder_changed",
                f"{len(changed)} file(s) changed since the task stopped ({names}). "
                "Confirm to continue anyway.",
            )
        root = Path(run.workspace)
        work = await self._worktree_of(run.id, root) or root
        permissions = await run_permissions.resolve(
            self._storage, over.permissions or run.permissions
        )
        crew = await self._crew(
            lineup.assignments,
            run.id,
            work,
            permissions,
            run.task,
            over.provider_id or run.provider_id,
            home=root,
        )
        crew = await self._with_checks(crew, None, root)
        marks = await run_marks.of(self._storage, run.id)
        crew = replace(crew, always_ask=marks.always_ask)
        if marks.private and crew.connected_repos is not None:
            crew = replace(crew, connected_repos=crew.connected_repos.for_private_source())
        if over.max_steps is not None:
            crew = self._with_max_steps(crew, lineup, over)
        crew.spend.load((state.get("stopped") or {}).get("spend") or {})
        gate = await self._gate_of(run.id, work, run.task, None)
        if gate is not None:
            crew = _with_guard(crew, gate)
        # Usage is stored when a run ends; an interrupted one has it only in its events.
        spent = await self._spent_so_far(run)
        note = continuation.EARLIER_ATTEMPT.format(reason=continuation.stopped_reason(run))
        extra = f"The person added: {over.instruction}" if over.instruction else ""
        context = "\n\n".join(p for p in (str(setup.get("context", "")), note, extra) if p)
        agents = [a.snapshot() for a in lineup.assignments]
        # One statement decides who continues when two people press the button at once.
        if not await self._storage.reopen_run(run.id, agents, permissions):
            if crew.toolkit is not None:
                await crew.toolkit.close()
            raise ConflictError("run_not_resumable", "This task is already being continued.")
        await self._storage.update_run_usage(run.id, spent.input_tokens, spent.output_tokens)
        run = await self.get(run.id)
        self._launch(
            run,
            lineup,
            work,
            context,
            crew,
            [],
            resume=state,
            kind=str(setup.get("kind", "")),
            gate=gate,
            changes=over.changes,
            note=f"{note} {extra}".strip(),
        )
        return run

    def _with_max_steps(self, crew: _Crew, lineup: Lineup, over: Overrides) -> _Crew:
        limit = min(over.max_steps or 1, self._settings.max_agent_steps)
        chosen = {
            a.key for a in lineup.assignments if over.nodes is None or a.node_id in over.nodes
        }
        members = {
            key: replace(member, max_steps=limit) if key in chosen else member
            for key, member in crew.members.items()
        }
        return replace(crew, members=members)

    async def _mark_stopped(self, run_id: str, spend: RunSpend | None) -> None:
        """Remember what the folder looked like, to warn before continuing."""
        saved = await self._storage.get_checkpoint(run_id)
        root = self._roots.get(run_id)
        if saved is None or root is None:
            return
        files = await asyncio.to_thread(continuation.fingerprint, root)
        stopped = {"files": files, "spend": spend.dump() if spend else {}}
        await self._storage.save_checkpoint_state(run_id, {**saved[1], "stopped": stopped})

    async def _gate_of(
        self, run_id: str | None, root: Path, task: str, runner_id: str | None
    ) -> SpecGate | None:
        """The spec gate an earlier run started with, for its resume or continuation."""
        if run_id is None:
            return None
        saved = await self._gate_state(run_id)
        if not saved:
            return None
        spec = await self._storage.get_spec(saved["spec_id"])
        if spec is None:
            return None
        return SpecGate(
            self._storage,
            spec,
            root,
            task,
            base=saved.get("base"),
            head=saved.get("head"),
            writes_tests=bool(saved.get("writes_tests")),
            on_device=runner_id is not None,
            branch=saved.get("branch"),
            in_worktree=saved.get("worktree") == str(root),
        )

    async def _gate_state(self, run_id: str) -> dict[str, Any]:
        events = await self._storage.list_events(run_id)
        saved = next((e.data.get("gate") for e in events if e.type == "run.started"), None)
        return saved or {}

    async def worktree_of(self, run_id: str, home: Path) -> Path | None:
        """Where a run of `home` worked, if that was a worktree. Raises once it is gone."""
        saved = (await self._gate_state(run_id)).get("worktree")
        found = await self._worktree_of(run_id, home)
        if saved and found is None:
            raise ConflictError("worktree_gone", "The folder this task worked in was removed.")
        return found

    async def _worktree_of(self, run_id: str | None, home: Path) -> Path | None:
        """The worktree an earlier run of `home` worked in, if it still exists."""
        if run_id is None:
            return None
        saved = (await self._gate_state(run_id)).get("worktree")
        earlier = await self._storage.get_run(run_id)
        if not saved or earlier is None or earlier.workspace != str(home):
            return None
        return Path(saved) if await asyncio.to_thread(Path(saved).is_dir) else None

    def uses(self, folder: Path) -> bool:
        """Whether an active run works in `folder` or inside it."""
        return any(root == folder or folder in root.parents for root in self._roots.values())

    async def _spent_so_far(self, run: RunRecord) -> Usage:
        stored = Usage(run.input_tokens, run.output_tokens)
        updates = [e for e in await self._storage.list_events(run.id) if e.type == "usage.updated"]
        if not updates:
            return stored
        data = updates[-1].data
        seen = Usage(int(data.get("input_tokens", 0)), int(data.get("output_tokens", 0)))
        return (
            seen
            if seen.input_tokens + seen.output_tokens > stored.input_tokens + stored.output_tokens
            else stored
        )

    async def _crew(
        self,
        assignments: list[Assignment],
        run_id: str,
        root: Path,
        permissions: Permissions,
        task: str,
        default_provider_id: str,
        runner_id: str | None = None,
        *,
        home: Path,
    ) -> _Crew:
        """Each agent with its model, tools and safeguards, plus what they share."""
        github = await self._github.client() if self._github else None
        connected = frozenset({"github"} if github else set())
        # MCP servers would work on the server's copy, not on the device's.
        toolkit = await self._mcp.toolkit(root) if self._mcp and runner_id is None else None
        extra = toolkit.tools if toolkit else ()
        if toolkit is not None and self._settings.projectmem_auto:
            await ensure_workspace(toolkit, root)
        recorder = (
            OutcomeRecorder(
                toolkit,
                root,
                task,
                emit=lambda kind, data: self.emit(run_id, kind, data),
                approve=lambda call: self._request_approval(run_id, call),
            )
            if toolkit is not None and toolkit.recording_servers
            else None
        )
        # Shared by every agent of this run, for per-task budgets (budgets.py).
        spend = RunSpend()
        telemetry = RunTelemetry(self._providers.cost)
        members = {
            a.key: await self._member(
                a,
                connected,
                permissions,
                extra,
                spend,
                run_id,
                home,  # memory goes by the workspace, not the worktree
                toolkit,
                recorder,
                default_provider_id,
                telemetry,
            )
            for a in assignments
        }
        if runner_id is not None:
            members = {key: self._on_runner(member, runner_id) for key, member in members.items()}
        run = await self._storage.get_run(run_id) if github else None
        # A new run isn't stored yet: it belongs to the project that is asking for it.
        project_id = run.project_id if run else project_for_new_rows()
        connected_repos = await repos.load(self._storage, project_id) if github else None
        return _Crew(members, toolkit, github, recorder, spend, telemetry, connected_repos)

    async def _with_checks(self, crew: _Crew, runner_id: str | None, home: Path) -> _Crew:
        """Hold every member to the test and lint commands of the folder's repository,
        else the project's, if there are any."""
        project = await self._storage.get_project(project_for_new_rows())
        if project is None:
            return crew
        linked = (await repos.load(self._storage, project.id)).effective_in(str(home))
        configured = (
            ("test", linked.test_command or project.test_command),
            ("lint", linked.lint_command or project.lint_command),
        )
        commands = tuple((label, command) for label, command in configured if command)
        if not commands:
            return crew
        tool = TOOLS_BY_NAME["run_command"]
        if runner_id is not None:
            # The checks run where the changes are: on the device.
            timeout_s = self._settings.command_timeout_s + 60
            tool = remote_tool(tool, self._runners, runner_id, timeout_s)
        checks = Checks(commands, tool)
        members = {key: replace(m, checks=checks) for key, m in crew.members.items()}
        return replace(crew, members=members)

    def _on_runner(self, member: Member, runner_id: str) -> Member:
        """The same member, with its file and command tools carried out on the device."""
        hub = self._runners
        if hub is None:
            raise ConflictError("runners_unavailable", "This server has no device runners.")
        timeout_s = self._settings.command_timeout_s + 60
        tools = tuple(
            remote_tool(t, hub, runner_id, timeout_s) if t.name in REMOTE_TOOL_NAMES else t
            for t in member.tools
        )
        return replace(member, tools=tools)

    def _launch(
        self,
        run: RunRecord,
        lineup: Lineup,
        root: Path,
        context: str,
        crew: _Crew,
        recalled: list[Recalled],
        *,
        resume: dict[str, Any] | None = None,
        kind: str = "",
        gate: SpecGate | None = None,
        external: WorkerSpec | None = None,
        changes: dict[str, object] | None = None,
        note: str = "",
    ) -> None:
        assignments, members, github = lineup.assignments, crew.members, crew.github
        if crew.toolkit is not None:
            self._toolkits[run.id] = crew.toolkit
        workspace_ = Workspace(
            root,
            max_output_chars=self._settings.max_tool_output_chars,
            command_timeout_s=self._settings.command_timeout_s,
            search_engine=self.search_engine,
            scanner=self.scanner,
            github=github,
            repos=crew.connected_repos,
            always_ask=crew.always_ask,
        )
        emit: Emit = lambda kind, data: self.emit(run.id, kind, data)  # noqa: E731
        approve: RequestApproval = lambda call: self._request_approval(run.id, call)  # noqa: E731
        worker: AgentLoop | GraphWorkflow

        def turns(node: str, title: str) -> TurnMemory:
            return TurnMemory(self._storage, run.id, node, title, note)

        def should_pause() -> bool:
            return run.id in self._pause_requests

        if external is not None:
            member = members["agent"]
            worker = ExternalWorker(
                external,
                workspace_,
                timeout_s=self._settings.worker_timeout_s,
                context=context,
                emit=emit,
                request_approval=approve,
                permissions=member.permissions,
                checks=member.checks,
                oversight=self._oversight(run),
                guard=member.guard,
            )
        elif run.mode is RunMode.TEAM:
            worker = GraphWorkflow(
                _stages(assignments, members),
                lineup.edges,
                workspace_,
                emit=emit,
                request_approval=approve,
                context=context,
                delegation=lineup.delegation,
                max_parallel=self._settings.max_parallel_agents,
                checkpoint=lambda state: self._storage.save_checkpoint_state(run.id, state),
                start_usage=Usage(run.input_tokens, run.output_tokens),
                oversight=self._oversight(run),
                outcomes=crew.recorder,
                gate=gate,
                pick_reviewer=self._reviewer_picker(run, assignments, crew),
                turns=turns,
                should_pause=should_pause,
            )
        else:
            member = members["agent"]
            worker = AgentLoop(
                member.provider,
                workspace_,
                emit=emit,
                request_approval=approve,
                max_steps=member.max_steps,
                tools=member.tools,
                role_prompt=_single_prompt(member.instructions, context),
                permissions=member.permissions,
                decisions=member.decisions,
                warnings=member.warnings,
                on_rejected=member.on_rejected,
                checks=member.checks,
                ladder=member.ladder,
                on_check=member.on_check,
                oversight=self._oversight(run),
                guard=member.guard,
                memory=turns("agent", "task"),
                should_pause=should_pause,
                meter=_meter_from(run),
            )
        # The first agent's model (with its budgets and fallbacks) suggests memories at the end.
        harvester = members[assignments[0].key].provider
        self._roots[run.id] = root
        checks = next((m.checks for m in members.values() if m.checks), None)
        labels = [label for label, _ in checks.commands] if checks else []
        self._tasks[run.id] = asyncio.create_task(
            self._execute(
                run,
                worker,
                recalled,
                harvester,
                resume=resume,
                changes=changes,
                # Routing figures are about models, which an external CLI does not report.
                telemetry=None if external else crew.telemetry,
                kind=kind,
                gate=gate,
                checks=labels,
                spend=crew.spend,
            )
        )

    def _oversight(self, run: RunRecord) -> Oversight:
        """The project's command rules, read as they are now, and its audit log (ADR 0034)."""

        async def rules() -> list[CommandRule]:
            project = await self._storage.get_project(run.project_id)
            return project.command_rules if project else []

        async def record(action: ActionRecord) -> None:
            await self._storage.add_audit(
                AuditEntry(
                    at=utcnow(),
                    actor_id="",
                    actor=run.created_by or "local",
                    project_id=run.project_id,
                    method="",
                    path=f"/api/v1/runs/{run.id}",
                    status=0,
                    run_id=run.id,
                    **asdict(action),
                )
            )

        return Oversight(rules, record)

    def _reviewer_picker(
        self, run: RunRecord, assignments: list[Assignment], crew: _Crew
    ) -> PickReviewer | None:
        """For spec runs: give the reviewer a model that didn't do the work (ADR 0033)."""
        agents = self._agents
        if agents is None:
            return None

        async def pick(node: str) -> Member:
            member = crew.members[node]
            mine = next(a for a in assignments if a.key == node)
            workers = [a for a in assignments if a.role in ("agent", "executor")]
            # Where each started, and where fallbacks or escalation have taken it since.
            used = [a.provider for a in workers]
            used += [getattr(crew.members[a.key].provider, "record", a.provider) for a in workers]

            def is_local(record: ProviderRecord) -> bool:
                return self._providers.capabilities(record).local

            # Work that must stay local, or simply is, is never sent out for its review.
            local_only = any(_must_stay_local(a) for a in (*workers, mine)) or (
                bool(used) and all(is_local(record) for record in used)
            )
            current = getattr(member.provider, "record", mine.provider)
            record, independent = await agents.independent_reviewer(
                current, used, run.provider_id, local_only=local_only
            )
            models = {r.model for r in used}
            name = mine.snapshot().name
            on_switch, on_compact = self._listeners(run.id, name)

            def accept(candidate: ProviderRecord) -> bool:
                if local_only and not is_local(candidate):
                    return False
                return not independent or candidate.model not in models

            client = self._providers.run_provider(
                record,
                crew.spend,
                on_switch,
                params=mine.agent.params if mine.agent else None,
                accept=accept,
                on_compact=on_compact,
            )
            message = (
                "A different model from the one that did the work."
                if independent
                else "No second model is connected for this work, so it is reviewed by the "
                "same model that did it."
            )
            await self.emit(
                run.id,
                "review.model",
                {
                    "agent_name": name,
                    "provider_name": record.name,
                    "model": record.model,
                    "independent": independent,
                    "message": message,
                },
            )
            instructions = mine.agent.instructions if mine.agent else ""
            metered = Metered(
                cast(Client, client), crew.telemetry, tier=lambda: "default", worker=False
            )
            return replace(member, provider=metered, ladder=None, instructions=instructions)

        return pick

    def _listeners(self, run_id: str, agent_name: str) -> tuple[OnSwitch, OnCompact]:
        """Tell the timeline when an agent's model changes or its history is compacted."""

        async def on_switch(old: ProviderRecord, new: ProviderRecord, exc: ProviderError) -> None:
            # Which quota ran out and what the agent uses now (quota.py).
            await self.emit(
                run_id,
                "provider.fallback",
                {
                    "agent_name": agent_name,
                    "from_provider": old.name,
                    "provider_name": new.name,
                    "model": new.model,
                    "reason": switch_reason(exc),
                    "message": exc.message,
                },
            )

        async def on_compact(messages: int, summarised: bool) -> None:
            data = {"agent_name": agent_name, "messages": messages, "summarised": summarised}
            await self.emit(run_id, "context.compacted", data)

        return on_switch, on_compact

    async def _recall(self, root: Path, task: str, files: list[str]) -> list[Recalled]:
        if self._memory is None:
            return []
        recalled: list[Recalled] = []
        try:
            recalled = await self._memory.recall(str(root), task, files)
            if self._pitfalls is not None:
                skip = {r.item.id for r in recalled}
                recalled += await self._pitfalls.confirmed(str(root), skip)
        except Exception:  # memory is a help, never a reason a task can't start
            logger.exception("Memory recall failed for %s", root)
        return recalled

    async def _member(
        self,
        assignment: Assignment,
        connected: frozenset[str],
        permissions: Permissions,
        mcp_tools: tuple[Tool, ...] = (),
        spend: RunSpend | None = None,
        run_id: str = "",
        root: Path | None = None,
        toolkit: McpToolkit | None = None,
        recorder: OutcomeRecorder | None = None,
        default_provider_id: str = "",
        telemetry: RunTelemetry | None = None,
    ) -> Member:
        agent_name = assignment.snapshot().name

        on_switch, on_compact = self._listeners(run_id, agent_name)

        agent = assignment.agent
        requirements = agent.requirements if agent else ModelRequirements()

        # "Local only" and the local tier are privacy promises: neither an outage nor a
        # failed check may move the work to the cloud.
        keep_local = requirements.local_only or assignment.tier == "local"
        climb_local = keep_local or (agent is not None and agent.tier == "local")
        run_spend = spend or RunSpend()

        def connect(record: ProviderRecord, local: bool = climb_local) -> Client:
            def accept(candidate: ProviderRecord) -> bool:
                return not local or self._providers.capabilities(candidate).local

            client = self._providers.run_provider(
                record,
                run_spend,
                on_switch,
                params=agent.params if agent else None,
                order=agent.fallback_provider_ids if agent else (),
                accept=accept,
                on_compact=on_compact,
            )
            return cast(Client, client)

        try:
            client = connect(assignment.provider, keep_local)
        except ProviderError as exc:
            raise AppError(exc.code, exc.message) from exc
        ladder = None
        agents = self._agents
        if agents is not None and assignment.tier != "default":

            async def find(
                tier: ModelTier, tried: frozenset[str]
            ) -> tuple[ModelTier, ProviderRecord] | None:
                return await agents.next_rung(
                    tier, agent_name, default_provider_id, tried, local_only=climb_local
                )

            ladder = TierLadder(agent_name, assignment.tier, client, find, connect)
        configured = (
            tuple(TOOLS_BY_NAME[n] for n in agent.tools if n in TOOLS_BY_NAME) if agent else TOOLS
        )
        tools = allowed(available_tools(configured, connected), permissions)
        acting_role = agent.role.value if agent else assignment.role
        if acting_role in MCP_ROLES:
            tools = (*tools, *mcp_tools)
        elif acting_role in READ_ONLY_ROLES:
            # Planners and reviewers get only the MCP tools the user marked read-only.
            tools = (*tools, *(t for t in mcp_tools if t.read_only))
        skills = await self._storage.get_skills(agent.skills) if agent else []
        if skills:
            tools = (*tools, read_skill_tool(skills))
        guard = None
        if self._memory is not None and root is not None:
            emit_run: Emit = lambda kind, data: self.emit(run_id, kind, data)  # noqa: E731
            tools = (
                *tools,
                *memory_tools(
                    self._memory, str(root), run_id=run_id, agent=agent_name, emit=emit_run
                ),
            )
            guard = decision_guard(self._memory, str(root))
        instructions = "\n\n".join(
            part
            for part in (agent.instructions if agent else "", agent_skills_prompt(skills))
            if part
        )
        snapshot = assignment.snapshot()
        answers: Client = ladder or client
        metered = None
        if telemetry is not None:
            metered = Metered(
                answers,
                telemetry,
                tier=lambda: ladder.tier if ladder else assignment.tier,
                worker=acting_role not in READ_ONLY_ROLES,
            )
        return Member(
            provider=metered or answers,
            on_check=metered.checked if metered else None,
            ladder=ladder,
            instructions=instructions,
            tools=tools,
            permissions=permissions,
            decisions=guard,
            warnings=precheck_warnings(toolkit) if toolkit is not None else None,
            on_rejected=recorder.rejected if recorder is not None else None,
            max_steps=min(agent.max_steps, self._settings.max_agent_steps)
            if agent
            else self._settings.max_agent_steps,
            info={
                "agent_id": snapshot.agent_id,
                "agent_name": snapshot.name,
                "provider_name": snapshot.provider_name,
                "model": snapshot.model,
                **({"job": assignment.job} if assignment.job else {}),
            },
        )

    @property
    def active_count(self) -> int:
        return len(self._tasks)

    async def get(self, run_id: str) -> RunRecord:
        run = await self._storage.get_run(run_id)
        if run is None:
            raise NotFoundError("run_not_found", "Run not found.")
        return run

    async def cancel(self, run_id: str) -> RunRecord:
        run = await self.get(run_id)
        task = self._tasks.get(run_id)
        if run.paused and task is None:
            await self.emit(
                run_id,
                "run.cancelled",
                {"error_code": "cancelled"},
                closes=RunStatus.CANCELLED,
            )
            return await self.get(run_id)
        if run.status.is_terminal or task is None:
            raise ConflictError("run_not_active", "Run is not active.")
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return await self.get(run_id)

    async def decide(self, approval_id: str, approve: bool, reason: str | None) -> ApprovalRecord:
        approval = await self._storage.get_approval(approval_id)
        if approval is None:
            raise NotFoundError("approval_not_found", "Approval not found.")
        if approve:
            await self._check_may_approve(approval.run_id)
        future = self._pending.get(approval_id)
        if approval.status is not ApprovalStatus.PENDING or future is None or future.done():
            raise ConflictError("approval_not_pending", "Approval is no longer pending.")
        status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
        await self._storage.decide_approval(approval_id, status)
        future.set_result(Decision(approved=approve, reason=reason, by=actor_name() or "local"))
        return approval.model_copy(update={"status": status, "decided_at": utcnow()})

    async def _check_may_approve(self, run_id: str) -> None:
        """What runs on someone's device is theirs alone to approve."""
        run = await self._storage.get_run(run_id)
        if run is None or run.runner_id is None or self._runners is None:
            return
        principal = current_principal.get()
        if principal is not None and principal.user_id != self._runners.owner(run.runner_id):
            raise AppError(
                "runner_not_yours",
                "This runs on someone's device; only its owner can approve it.",
                status_code=403,
            )

    async def emit(
        self, run_id: str, kind: str, data: dict[str, Any], *, closes: RunStatus | None = None
    ) -> None:
        self.bus.publish(await self._storage.add_event(run_id, kind, data, closes=closes))
        if kind == "plan.step_completed":
            await self._record_step(run_id)

    async def _record_step(self, run_id: str) -> None:
        """Keep the files of a task about an issue, so it can be committed step by step."""
        root = self._roots.get(run_id)
        if root is None or not await self._storage.get_setting(f"{ISSUES_PREFIX}:{run_id}"):
            return
        try:
            await step_commits.record(self._storage, run_id, root)
        except (AppError, OSError):
            logger.warning("Could not keep the files of a step", exc_info=True)

    async def shutdown(self) -> None:
        # Runs stopped by a shutdown stay interrupted (not cancelled), so team runs can resume.
        self._closing = True
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # -- internals --------------------------------------------------------

    async def _execute(
        self,
        run: RunRecord,
        loop: AgentLoop | GraphWorkflow,
        recalled: list[Recalled],
        harvester: ChatProvider | None = None,
        *,
        resume: dict[str, Any] | None = None,
        telemetry: RunTelemetry | None = None,
        kind: str = "",
        gate: SpecGate | None = None,
        checks: list[str] | None = None,
        spend: RunSpend | None = None,
        changes: dict[str, object] | None = None,
    ) -> None:
        if resume is not None:
            done = [node for node in resume.get("outputs", {})]
            await self.emit(run.id, "run.resumed", {"completed_nodes": done, **(changes or {})})
        else:
            await self._announce(run, recalled, gate, checks or [])
        try:
            if gate is not None:
                await self._note(run.id, await gate.notice())
                if isinstance(loop, AgentLoop) or not any(a.role == "reviewer" for a in run.agents):
                    await self._note(run.id, "No reviewer takes part in this task.")
            outcome = await self._outcome(run, loop, resume, gate)
            usage = loop.usage
            # Before the memory suggestions, which aren't part of the task's own cost.
            if telemetry is not None and outcome[0] is not RunStatus.CANCELLED:
                completed = outcome[0] is RunStatus.COMPLETED
                await self._record_routing(run, telemetry, kind, completed)
            if outcome[0] is RunStatus.COMPLETED and harvester is not None:
                usage = usage + await self._harvest(run, harvester, outcome[2].get("result", ""))
            if gate is not None and spend is not None:
                await self._record_evidence(run, gate, spend)
            if outcome[0] is not RunStatus.CANCELLED:
                # After _harvest, which skips runs that already wrote a memory.
                await self._note_pitfalls(run)
            if outcome[0] is not RunStatus.COMPLETED:
                await self._mark_stopped(run.id, spend)
            await self._finish(run.id, *outcome, usage=usage)
        finally:
            self._tasks.pop(run.id, None)
            self._roots.pop(run.id, None)
            self._pause_requests.discard(run.id)
            toolkit = self._toolkits.pop(run.id, None)
            if toolkit is not None:
                await toolkit.close()

    async def _record_evidence(self, run: RunRecord, gate: SpecGate, spend: RunSpend) -> None:
        """What a pull request will say about this run (ADR 0037): its files and its cost."""
        try:
            usage = []
            for provider in await self._storage.list_providers():
                used = spend.of(provider.id)
                if not used.requests:
                    continue
                # Unpriced calls are counted as 0 for budgets; here they are "unknown".
                priced = self._providers.capabilities(provider).estimate_cost(1, 1) is not None
                usage.append(
                    {
                        "model": provider.model,
                        "input_tokens": used.input_tokens,
                        "output_tokens": used.output_tokens,
                        "cost": used.cost if priced else None,
                    }
                )
            data = {"usage": usage, "tree": await gate.tree(), "commit": await gate.commit()}
            await self.emit(run.id, "run.evidence", data)
        except Exception:  # the run's outcome stands; the pull request says it is missing
            logger.exception("Could not record the evidence of run %s", run.id)

    async def _record_routing(
        self, run: RunRecord, telemetry: RunTelemetry, kind: str, completed: bool
    ) -> None:
        try:
            records = telemetry.records(run.id, kind, project_for_new_rows(), completed=completed)
            await self._storage.add_routing_records(records)
        except Exception:  # telemetry never changes a run's outcome
            logger.exception("Could not record routing telemetry for run %s", run.id)

    async def _note(self, run_id: str, message: str) -> None:
        await self.emit(run_id, "acceptance.notice", {"message": message})

    async def _announce(
        self,
        run: RunRecord,
        recalled: list[Recalled],
        gate: SpecGate | None = None,
        checks: list[str] | None = None,
    ) -> None:
        """The run's first events: start, recalled memories, models picked for agents."""
        started: dict[str, Any] = {"task": run.task, "workspace": run.workspace}
        if gate is not None:
            started["gate"] = gate.state()
            # Which checks the project had, so "none" and "never ran" stay apart.
            started["checks"] = checks or []
        await self.emit(run.id, "run.started", started)
        if recalled:
            # Which memories went into the agents' brief, and why (memory/service.py).
            await self.emit(
                run.id,
                "memory.recalled",
                {
                    "agent_name": None,
                    "query": None,
                    "items": [
                        {
                            "id": r.item.id,
                            "title": r.item.title,
                            "kind": r.item.kind.value,
                            "reason": r.reason,
                        }
                        for r in recalled
                    ],
                },
            )
        for agent in run.agents:
            if agent.selection:
                # Explain models picked from an agent's requirements (model_selection.py).
                await self.emit(
                    run.id,
                    "model.selected",
                    {
                        "agent_name": agent.name,
                        "provider_name": agent.provider_name,
                        "model": agent.model,
                        "reason": agent.selection,
                    },
                )

    async def _outcome(
        self,
        run: RunRecord,
        loop: AgentLoop | GraphWorkflow,
        resume: dict[str, Any] | None,
        gate: SpecGate | None = None,
    ) -> tuple[RunStatus, str, dict[str, Any]]:
        try:
            if isinstance(loop, GraphWorkflow):
                summary = await loop.run(run.task, resume)
            else:
                summary = await loop.run(run.task)
            if gate is not None:
                # Whatever the agents or the reviewer said, the files decide.
                if findings := await gate.violations():
                    issues = "\n".join(f"- {finding}" for finding in findings)
                    raise VerificationError(f"{REJECTED}\n{issues}")
                if message := await gate.finish():
                    await self._note(run.id, message)
                if gate.worktree is not None and gate.branch:
                    await self._note(
                        run.id,
                        await _keep(
                            gate.worktree,
                            gate.branch,
                            run.task,
                            await repos.load(self._storage, run.project_id),
                            run.workspace,
                        ),
                    )
        except asyncio.CancelledError:
            if self._closing:
                # Left active on purpose: the next start marks it interrupted (resumable).
                await self.emit(run.id, "run.interrupted", {"reason": "server_shutdown"})
                raise
            return RunStatus.CANCELLED, "run.cancelled", {"error_code": "cancelled"}
        except PauseRequested:
            paused = pausing.pause_for("paused_by_person", False, None)
            data = {"error": "Paused.", "error_code": "paused_by_person", "paused": paused}
            return RunStatus.FAILED, "run.failed", data
        except (ProviderError, StepLimitError, VerificationError, AppError) as exc:
            message = exc.message if isinstance(exc, ProviderError | AppError) else str(exc)
            if isinstance(exc, ProviderError | AppError):
                code = exc.code
            else:
                code = "step_limit" if isinstance(exc, StepLimitError) else "check_failed"
            data = {"error": message, "error_code": code}
            if paused := await self._pause_record(run, code, exc):
                data["paused"] = paused
            return RunStatus.FAILED, "run.failed", data
        except Exception:
            logger.exception("Run %s crashed", run.id)
            error = "Internal error while running the agent. See server logs."
            return RunStatus.FAILED, "run.failed", {"error": error, "error_code": "internal"}
        return RunStatus.COMPLETED, "run.completed", {"result": summary}

    async def _pause_record(
        self, run: RunRecord, code: str, exc: Exception
    ) -> dict[str, Any] | None:
        """Pause data when the project pauses for this cause and there is progress to keep."""
        saved = await self._storage.get_checkpoint(run.id)
        if saved is None or run.runner_id or not saved[0].get("pause", True):
            return None
        if not (await pausing.policy(self._storage)).enabled:
            return None
        retryable = bool(getattr(exc, "retryable", False))
        return pausing.pause_for(code, retryable, getattr(exc, "retry_after_s", None))

    async def pause(self, run_id: str) -> RunRecord:
        """Pause after the step that is running."""
        run = await self.get(run_id)
        saved = await self._storage.get_checkpoint(run_id)
        if run_id not in self._tasks or saved is None or run.runner_id:
            raise ConflictError("run_not_pausable", "This task can't be paused.")
        self._pause_requests.add(run_id)
        return run

    async def _harvest(self, run: RunRecord, provider: ChatProvider, summary: str) -> Usage:
        """Suggest memories from a finished run, saved as proposals for the user to confirm.

        Skipped when memory or extraction is off, or when the agents already recorded
        something. A failure here never changes the run's outcome.
        """
        if self._memory is None or not self._settings.memory_extract:
            return Usage()
        events = await self._storage.list_events(run.id)
        # A private repository's text stays out of memory, which other work can read.
        if (await run_marks.of(self._storage, run.id)).private:
            return Usage()
        if any(e.type == "memory.written" for e in events):
            return Usage()
        try:
            drafts, used = await asyncio.wait_for(
                suggest(provider, digest(run.task, summary or "", events)), EXTRACT_TIMEOUT_S
            )
        except (ProviderError, TimeoutError) as exc:
            logger.warning("Memory suggestions for run %s skipped: %s", run.id, exc)
            return Usage()
        except Exception:
            logger.exception("Memory suggestions for run %s failed", run.id)
            return Usage()
        source = MemorySource(type=SourceType.AGENT, run_id=run.id, agent=EXTRACT_AGENT)
        for draft in drafts:
            try:
                item = await self._memory.create(run.workspace, draft, source)
            except AppError as exc:  # e.g. a path outside the workspace: drop that item
                logger.info("Dropped a suggested memory for run %s: %s", run.id, exc.message)
                continue
            await self.emit(
                run.id,
                "memory.written",
                {
                    "agent_name": EXTRACT_AGENT,
                    "id": item.id,
                    "kind": item.kind.value,
                    "title": item.title,
                    "status": item.status.value,
                    "reasons": ["suggested after the task"],
                },
            )
        return used

    async def _note_pitfalls(self, run: RunRecord) -> None:
        """Propose checks that keep failing the same way. Never changes the run's outcome."""
        if self._pitfalls is None:
            return
        try:
            for item in await self._pitfalls.suggest(run):
                await self.emit(
                    run.id,
                    "memory.written",
                    {
                        "agent_name": PITFALL_AGENT,
                        "id": item.id,
                        "kind": item.kind.value,
                        "title": item.title,
                        "status": item.status.value,
                        "reasons": ["the same check failed this way more than once"],
                    },
                )
        except Exception:
            logger.exception("Pitfall check for run %s failed", run.id)

    async def _finish(
        self, run_id: str, status: RunStatus, kind: str, data: dict[str, Any], *, usage: Usage
    ) -> None:
        await self._storage.update_run_usage(run_id, usage.input_tokens, usage.output_tokens)
        await self.emit(run_id, kind, data, closes=status)
        if status is RunStatus.COMPLETED:  # a stopped task keeps its progress to continue
            await self._storage.drop_checkpoint(run_id)

    async def _request_approval(self, run_id: str, call: ToolCall) -> Decision:
        approval = ApprovalRecord(
            id=uuid.uuid4().hex,
            run_id=run_id,
            tool=call.name,
            arguments=call.arguments,
            status=ApprovalStatus.PENDING,
            created_at=utcnow(),
        )
        future: asyncio.Future[Decision] = asyncio.get_running_loop().create_future()
        self._pending[approval.id] = future
        # Parallel branches can wait on several approvals at once (graph.py).
        self._waiting[run_id] += 1
        saving = asyncio.ensure_future(self._storage.add_approval(approval))
        try:
            await asyncio.shield(saving)
            await self.emit(
                run_id,
                "approval.requested",
                {
                    "approval_id": approval.id,
                    "call_id": call.id,
                    "tool": call.name,
                    "arguments": call.arguments,
                    # Which agent asks (role, node, name), so queued approvals stay clear.
                    **dict(acting_agent.get()),
                },
            )
            decision = await future
        except asyncio.CancelledError:
            # A cancel must not leave the question open, even while it is being saved.
            await asyncio.wait([saving])
            await self._storage.decide_approval(approval.id, ApprovalStatus.EXPIRED)
            await self.emit(run_id, "approval.expired", {"approval_id": approval.id})
            raise
        finally:
            self._pending.pop(approval.id, None)
            self._waiting[run_id] -= 1
            if self._waiting[run_id] <= 0:
                self._waiting.pop(run_id, None)
        if run_id not in self._waiting:  # still awaiting while another approval is open
            await self._storage.update_run_status(run_id, RunStatus.RUNNING)
        await self.emit(
            run_id,
            "approval.decided",
            {"approval_id": approval.id, "approved": decision.approved, "reason": decision.reason},
        )
        return decision


@dataclass(frozen=True)
class _Crew:
    members: dict[str, Member]
    toolkit: McpToolkit | None
    github: Any
    recorder: OutcomeRecorder | None
    # Shared by the run's model clients, for per-task budgets.
    spend: RunSpend
    telemetry: RunTelemetry
    connected_repos: repos.Repositories | None = None
    always_ask: bool = False


def _must_stay_local(assignment: Assignment) -> bool:
    agent = assignment.agent
    local = agent is not None and (agent.requirements.local_only or agent.tier == "local")
    return local or assignment.tier == "local"


def _meter_from(run: RunRecord) -> UsageMeter:
    """Counting on from what the task used before it continued."""
    meter = UsageMeter()
    meter.total = Usage(run.input_tokens, run.output_tokens)
    return meter


def _with_guard(crew: _Crew, gate: SpecGate) -> _Crew:
    """Refuse a push or pull request while an acceptance test is tampered with."""

    async def guard() -> str | None:
        findings = await gate.violations()
        return " ".join(findings) if findings else None

    members = {
        key: replace(
            m,
            guard=guard,
            # A tracked task gets one pull request, opened by AgentForge with its evidence.
            tools=tuple(t for t in m.tools if not (gate.branch and t.name == CREATE_PR)),
        )
        for key, m in crew.members.items()
    }
    return replace(crew, members=members)


async def _keep(
    worktree: Path, branch: str, task: str, connected: repos.Repositories, workspace: str
) -> str:
    """Put a finished task's work on its branch, where later tasks and the owner see it."""
    title = next((line[6:] for line in task.splitlines() if line.startswith("Task: ")), branch)
    await commit_work(worktree, branch, connected.effective_in(workspace).commit_message(title))
    return (
        f"This task worked in its own copy of the project. Its work is on the branch "
        f"`{branch}`, not in your folder, until you merge it."
    )


def _publish_brief(gate: SpecGate) -> str:
    if not gate.branch:
        return ""
    if gate.worktree is not None:
        return (
            f"You work in your own git worktree, already on the branch `{gate.branch}`. To "
            "publish this work, commit it there and push that branch with git_push; don't "
            "switch branches. Don't open a pull request: AgentForge opens it with the "
            "recorded evidence, after the owner approves it."
        )
    return (
        f"To publish this work, commit it on the branch `{gate.branch}` (create it if it is "
        "missing) and push that branch with git_push. Don't open a pull request: AgentForge "
        "opens it with the recorded evidence, after the owner approves it."
    )


def _stages(assignments: list[Assignment], members: dict[str, Member]) -> list[Stage]:
    """Workflow stages with unique display names (delegation addresses agents by name)."""
    stages, seen = [], {}
    for a in assignments:
        name = a.agent.name if a.agent else a.role.title()
        seen[name] = seen.get(name, 0) + 1
        unique = name if seen[name] == 1 else f"{name} {seen[name]}"
        stages.append(Stage(id=a.key, role=a.role, name=unique, member=members[a.key], job=a.job))
    return stages


def _single_prompt(instructions: str, context: str) -> str:
    parts = []
    if instructions:
        parts.append(f"Additional instructions:\n{instructions}")
    if context:
        parts.append(context)
    return "\n\n".join(parts)
