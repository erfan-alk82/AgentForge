"""The storage contract: what the rest of AgentForge may ask of persistence.

Services depend on `StorageBackend`, never on a concrete database. `SqliteStorage` (storage.py)
is the embedded implementation; ADR 0015 describes how further backends plug in. A new backend
must pass tests/test_storage_contract.py, which runs the same expectations against every backend.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from agentforge.models import (
    AgentRecord,
    ApprovalRecord,
    ApprovalStatus,
    AuditEntry,
    ChatMessageRecord,
    ChatRecord,
    ImportBundle,
    McpServerRecord,
    MemberRecord,
    ProjectEvent,
    ProjectRecord,
    ProviderRecord,
    ProviderUsage,
    PruneCounts,
    RoutingRecord,
    RunEvent,
    RunRecord,
    RunStatus,
    SessionRecord,
    SkillRecord,
    SkillSourceRecord,
    SpecRecord,
    TaskRecord,
    UserRecord,
    WorkflowRecord,
    WorkspaceRecord,
)

if TYPE_CHECKING:
    # Only for the signatures below. Importing the memory package here would be circular.
    from agentforge.memory.models import MemoryChange, MemoryEdge, MemoryItem

RUN_LIST_LIMIT = 100
INTERRUPTED = "Interrupted by server restart."


@runtime_checkable
class StorageBackend(Protocol):
    """Everything services persist. All methods are safe to call from the event loop."""

    async def save_user(self, user: UserRecord) -> None: ...
    async def get_user(self, user_id: str) -> UserRecord | None: ...
    async def get_user_by_name(self, name: str) -> UserRecord | None: ...
    async def list_users(self) -> list[UserRecord]: ...
    async def add_session(self, session: SessionRecord) -> None: ...
    async def get_session(self, token_hash: str) -> SessionRecord | None: ...
    async def delete_session(self, token_hash: str) -> None: ...
    async def delete_user_sessions(self, user_id: str) -> None: ...
    async def delete_expired_sessions(self, now: datetime) -> None: ...
    async def save_project(self, project: ProjectRecord) -> None: ...
    async def get_project(self, project_id: str) -> ProjectRecord | None: ...
    async def list_projects(self) -> list[ProjectRecord]: ...
    async def set_member(self, project_id: str, user_id: str, role: str) -> None: ...
    async def remove_member(self, project_id: str, user_id: str) -> None: ...
    async def list_members(self, project_id: str) -> list[MemberRecord]: ...
    async def memberships(self, user_id: str) -> dict[str, str]: ...
    async def add_audit(self, entry: AuditEntry) -> None: ...
    async def list_audit(
        self, project_id: str | None, limit: int, *, actions_only: bool = False
    ) -> list[AuditEntry]: ...
    async def workspace_folders(self) -> list[tuple[str, str]]: ...
    async def set_provider_sharing(self, provider_id: str, project_ids: list[str]) -> None: ...
    async def encrypt_secrets(self) -> int: ...
    async def erase_counts(self, project_id: str | None) -> tuple[dict[str, int], int]:
        """What erasing a project (None: everything) would delete by table, and how many
        tasks are running there."""

    async def erase_data(
        self, project_id: str | None, *, fresh: ProjectRecord, audit: AuditEntry
    ) -> dict[str, int]:
        """Delete it all, reset `fresh`'s project and record the audit entry, or do nothing."""

    async def import_data(self, bundle: ImportBundle) -> None:
        """Add everything in the bundle to the current project, or nothing."""

    async def prune_history(
        self,
        project_id: str,
        *,
        events_before: datetime | None = None,
        runs_before: datetime | None = None,
        chats_before: datetime | None = None,
        dry_run: bool = False,
    ) -> PruneCounts:
        """Delete a project's finished history older than the given times. Running and
        resumable runs, and runs a task or specification points at, are never touched."""

    async def list_project_events(
        self, project_id: str, after_seq: int, limit: int = 500
    ) -> list[ProjectEvent]: ...
    async def last_project_seq(self, project_id: str) -> int: ...

    # specifications
    async def save_spec(self, spec: SpecRecord) -> None: ...
    async def get_spec(self, spec_id: str) -> SpecRecord | None: ...
    async def list_specs(self, limit: int = 100) -> list[SpecRecord]: ...

    # tasks
    async def save_task(self, task: TaskRecord) -> None: ...
    async def get_task(self, task_id: str) -> TaskRecord | None: ...
    async def list_tasks(self, limit: int = 500) -> list[TaskRecord]: ...
    async def delete_task(self, task_id: str) -> None: ...
    async def claim_task(
        self, task_id: str, holder: str, until: datetime, *, start: bool = False
    ) -> bool: ...
    async def renew_task(self, task_id: str, until: datetime) -> None: ...
    async def release_task(self, task_id: str) -> None: ...

    def close(self) -> None:
        """Release connections. The backend is unusable afterwards."""

    async def add_provider(self, provider: ProviderRecord) -> ProviderRecord: ...

    async def update_provider(self, provider: ProviderRecord) -> ProviderRecord: ...

    async def add_routing_records(self, records: list[RoutingRecord]) -> None: ...
    async def list_routing_records(self, limit: int = 5000) -> list[RoutingRecord]: ...
    async def add_provider_usage(
        self, provider_id: str, day: str, input_tokens: int, output_tokens: int, cost: float
    ) -> None:
        """Count one model call against the provider's usage for `day` (UTC, YYYY-MM-DD)."""

    async def provider_usage(self, day: str) -> dict[str, ProviderUsage]:
        """Usage per provider id on `day`."""

    async def get_provider(self, provider_id: str) -> ProviderRecord | None: ...

    async def list_providers(self) -> list[ProviderRecord]: ...

    async def delete_provider(self, provider_id: str) -> None: ...

    async def add_run(self, run: RunRecord) -> RunRecord: ...

    async def update_run_status(
        self, run_id: str, status: RunStatus, *, result: str | None = None, error: str | None = None
    ) -> None: ...

    async def update_run_usage(
        self, run_id: str, input_tokens: int, output_tokens: int
    ) -> None: ...

    async def get_run(self, run_id: str) -> RunRecord | None: ...

    async def list_runs(self, limit: int = RUN_LIST_LIMIT) -> list[RunRecord]: ...

    async def fail_interrupted_runs(self) -> list[str]:
        """Mark runs and approvals left active by a previous process as finished."""

    async def reopen_run(self, run_id: str) -> None:
        """Set an interrupted run running again (resume)."""

    async def save_checkpoint_setup(self, run_id: str, setup: dict[str, Any]) -> None: ...

    async def save_checkpoint_state(self, run_id: str, state: dict[str, Any]) -> None: ...

    async def get_checkpoint(self, run_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """(setup, state) of a run's checkpoint, if it has one."""

    async def drop_checkpoint(self, run_id: str) -> None: ...

    async def checkpointed_run_ids(self) -> set[str]: ...

    async def add_event(
        self,
        run_id: str,
        event_type: str,
        data: dict[str, Any],
        *,
        closes: RunStatus | None = None,
    ) -> RunEvent: ...

    async def list_events(self, run_id: str, after_seq: int = 0) -> list[RunEvent]: ...

    async def add_approval(self, approval: ApprovalRecord) -> ApprovalRecord: ...

    async def decide_approval(self, approval_id: str, status: ApprovalStatus) -> None: ...

    async def get_approval(self, approval_id: str) -> ApprovalRecord | None: ...

    async def run_statistics(self, *, since: str, failures: int) -> dict[str, Any]:
        """Aggregates for the monitoring page (one round trip per query, all bounded)."""

    async def save_agent(self, agent: AgentRecord) -> AgentRecord: ...

    async def list_agents(self) -> list[AgentRecord]: ...

    async def get_agent(self, agent_id: str) -> AgentRecord | None: ...

    async def delete_agent(self, agent_id: str) -> None: ...

    async def get_setting(self, key: str) -> Any: ...

    async def set_setting(self, key: str, value: Any) -> None: ...

    async def save_workflow(self, workflow: WorkflowRecord) -> WorkflowRecord: ...

    async def list_workflows(self) -> list[WorkflowRecord]: ...

    async def get_workflow(self, workflow_id: str) -> WorkflowRecord | None: ...

    async def delete_workflow(self, workflow_id: str) -> None: ...

    async def save_skill(self, skill: SkillRecord) -> SkillRecord: ...

    async def add_skill_version(self, skill: SkillRecord, keep: int) -> None:
        """Remember a skill as it was, keeping only the newest `keep` versions."""

    async def list_skill_versions(self, skill_id: str) -> list[tuple[int, str, SkillRecord]]:
        """(version id, saved at, the skill as it was), newest first."""

    async def delete_skill_versions(self, skill_id: str) -> None: ...

    async def save_skill_source(self, source: SkillSourceRecord) -> SkillSourceRecord: ...

    async def list_skill_sources(self) -> list[SkillSourceRecord]: ...

    async def delete_skill_source(self, source_id: str) -> None: ...

    async def list_skills(self) -> list[SkillRecord]: ...

    async def get_skills(self, skill_ids: list[str]) -> list[SkillRecord]:
        """Skills in the given order; unknown ids are skipped."""

    async def delete_skill(self, skill_id: str) -> None: ...

    async def runs_by_workspace(self) -> dict[str, tuple[int, str | None]]:
        """Workspace path -> (number of runs, latest run time)."""

    async def list_runs_in_workspace(self, path: str, limit: int = 20) -> list[RunRecord]: ...

    async def save_chat(self, chat: ChatRecord) -> ChatRecord: ...

    async def list_chats(self, limit: int = RUN_LIST_LIMIT) -> list[ChatRecord]: ...

    async def get_chat(self, chat_id: str) -> ChatRecord | None: ...

    async def delete_chat(self, chat_id: str) -> None: ...

    async def add_chat_message(self, message: ChatMessageRecord) -> ChatMessageRecord: ...

    async def list_chat_messages(self, chat_id: str) -> list[ChatMessageRecord]: ...

    async def save_mcp_server(self, server: McpServerRecord) -> McpServerRecord: ...

    async def list_mcp_servers(self) -> list[McpServerRecord]: ...

    async def get_mcp_server(self, server_id: str) -> McpServerRecord | None: ...

    async def delete_mcp_server(self, server_id: str) -> None: ...

    async def add_workspace(self, workspace: WorkspaceRecord) -> WorkspaceRecord: ...

    async def list_workspaces(self) -> list[WorkspaceRecord]: ...

    async def get_workspace(self, workspace_id: str) -> WorkspaceRecord | None: ...

    async def find_workspace_by_path(self, path: str) -> WorkspaceRecord | None: ...

    async def rename_workspace(self, workspace_id: str, name: str) -> None: ...

    async def touch_workspace(self, workspace_id: str) -> None: ...

    async def delete_workspace(self, workspace_id: str) -> None: ...

    async def list_approvals(
        self, status: ApprovalStatus | None = None
    ) -> list[ApprovalRecord]: ...

    # -- memory graph (memory/service.py) ----------------------------------------------------

    async def save_memory_item(
        self,
        item: MemoryItem,
        *,
        actor: str,
        action: str,
        before: MemoryItem | None = None,
        at: datetime,
    ) -> MemoryItem:
        """Insert or replace an item and record the change, in one transaction."""

    async def get_memory_item(self, item_id: str) -> MemoryItem | None: ...

    async def list_memory_items(
        self, workspace: str, *, include_deleted: bool = False
    ) -> list[MemoryItem]:
        """A workspace's items, most recently changed first."""

    async def purge_memory_item(self, item_id: str, *, actor: str, at: datetime) -> None:
        """Remove an item, its links and its past versions; only a 'purged' entry stays."""

    async def memory_history(self, item_id: str) -> list[MemoryChange]:
        """An item's changes, newest first."""

    async def add_memory_edge(self, edge: MemoryEdge) -> bool:
        """Store a link; False when the same link already exists."""

    async def remove_memory_edge(self, edge_id: str) -> MemoryEdge | None: ...

    async def list_memory_edges(self, workspace: str) -> list[MemoryEdge]: ...
