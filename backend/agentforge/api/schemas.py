"""Request and response schemas for the public HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from agentforge.agent import continuation
from agentforge.agents_service import AgentInput
from agentforge.approval_inbox import MAX_BATCH, InboxItem
from agentforge.identity import current_project, may_change_owned, session_user
from agentforge.issues import IssueRef
from agentforge.models import (
    AgentRecord,
    AgentRole,
    ApprovalRecord,
    ApprovalStatus,
    ModelCapabilities,
    ModelParams,
    ModelRequirements,
    ModelTier,
    Permissions,
    ProviderKind,
    ProviderLimits,
    ProviderRecord,
    RunAgent,
    RunMode,
    RunRecord,
    RunStatus,
    WorkspaceRecord,
)
from agentforge.provider_registry import ResolvedCapabilities
from agentforge.provider_service import ProviderInput, ProviderService

API_KEY_HINT_CHARS = 4
MIN_BASE_URL_CHARS = 8


def _http_url(value: str) -> str:
    if not value.startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    return value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ApiKey = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class HealthResponse(BaseModel):
    status: Literal["ok"]


class StatusResponse(BaseModel):
    version: str
    provider_count: int
    default_workspace: str
    in_container: bool = Field(description="True when the API runs inside Docker.")
    workspace_roots: list[str] = Field(description="Folders workspaces must live in, if any.")
    litellm_available: bool = Field(
        default=False, description="True when the optional LiteLLM adapter is installed."
    )
    database: Literal["sqlite", "postgresql"] = Field(
        default="sqlite", description="Which database backend is in use. Never the connection URL."
    )
    command_sandbox: Literal["none"] = Field(
        default="none",
        description="How commands are isolated on this machine. None: they run as your user.",
    )
    command_cleanup: str = Field(
        default="", description="How a command and what it started are stopped."
    )


class ProviderCreate(BaseModel):
    name: Name
    kind: ProviderKind
    # Required except for LiteLLM, where the model name usually selects the service.
    base_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    model: ModelId
    api_key: ApiKey | None = None
    # Your own values for this provider; they win over the built-in registry.
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)
    # Budgets and request rate; empty means no limits.
    limits: ProviderLimits = Field(default_factory=ProviderLimits)
    # Another provider to switch to when this one's quota, credit or budget runs out.
    fallback_provider_id: Annotated[str, StringConstraints(max_length=64)] | None = None

    @model_validator(mode="after")
    def _check_base_url(self) -> ProviderCreate:
        if self.kind is ProviderKind.LITELLM and not self.base_url:
            return self
        if len(self.base_url) < MIN_BASE_URL_CHARS:
            raise ValueError("base_url is required for this provider kind")
        _http_url(self.base_url)
        return self

    def to_input(self) -> ProviderInput:
        return ProviderInput(
            self.name,
            self.kind,
            self.base_url,
            self.model,
            self.api_key,
            self.capabilities,
            self.limits,
            self.fallback_provider_id or None,
        )


class ProviderUpdate(ProviderCreate):
    """`api_key` omitted keeps the stored key; `clear_api_key` removes it."""

    clear_api_key: bool = False


class CapabilitiesOut(ModelCapabilities):
    """Resolved capabilities: the user's values, then the registry; None = unknown."""

    local: bool
    preset: str | None
    known_model: str | None
    sources: dict[str, str]
    prices_as_of: str | None
    pricing_url: str | None
    note: str | None
    warnings: list[str]

    @classmethod
    def of(cls, resolved: ResolvedCapabilities) -> CapabilitiesOut:
        return cls(
            **resolved.capabilities.model_dump(),
            local=resolved.local,
            preset=resolved.preset,
            known_model=resolved.known_model,
            sources=dict(resolved.sources),
            prices_as_of=resolved.prices_as_of,
            pricing_url=resolved.pricing_url,
            note=resolved.note,
            warnings=list(resolved.warnings),
        )


class SharingIn(BaseModel):
    project_ids: list[Annotated[str, StringConstraints(max_length=64)]] = Field(max_length=100)


class ProviderOut(BaseModel):
    id: str
    name: str
    kind: ProviderKind
    base_url: str
    model: str
    has_api_key: bool
    api_key_hint: str | None = Field(description="Last characters of the key, never the key.")
    created_at: datetime
    # The user's own values, as saved.
    overrides: ModelCapabilities
    capabilities: CapabilitiesOut
    limits: ProviderLimits
    fallback_provider_id: str | None
    # Users mode: whose key this is to the caller, and whether this project may use it.
    can_manage: bool = True
    can_share: bool = False
    shared_here: bool = False
    shared_projects: list[str] = Field(default_factory=list)

    @classmethod
    def from_record(cls, record: ProviderRecord) -> ProviderOut:
        key = record.api_key
        hint = f"…{key[-API_KEY_HINT_CHARS:]}" if key and len(key) > 8 else None
        manage = may_change_owned(record.owner_id)
        return cls(
            can_manage=manage,
            can_share=manage and session_user() is not None,
            shared_here=current_project() in record.shared_projects,
            shared_projects=record.shared_projects if manage else [],
            id=record.id,
            name=record.name,
            kind=record.kind,
            base_url=record.base_url,
            model=record.model,
            has_api_key=bool(key),
            api_key_hint=hint,
            created_at=record.created_at,
            overrides=record.capabilities,
            capabilities=CapabilitiesOut.of(ProviderService.capabilities(record)),
            limits=record.limits,
            fallback_provider_id=record.fallback_provider_id,
        )


class ConnectionTestOut(BaseModel):
    ok: bool
    latency_ms: int
    message: str


Task = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]


class UploadIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    # Base64; 10 MB of data is about 13.4 MB encoded.
    content_base64: str = Field(max_length=14_000_000)


class RunCreate(BaseModel):
    task: Task
    issues: list[IssueRef] = Field(
        default_factory=list,
        max_length=5,
        description="Issues of connected repositories to work on; their text goes to the agent.",
    )
    provider_id: str = Field(min_length=1, max_length=64)
    mode: RunMode = Field(
        default=RunMode.SINGLE, description="single agent, or a planner/executor/reviewer team"
    )
    workspace_id: str | None = Field(default=None, max_length=64)
    worker: str = Field(
        default="native",
        max_length=40,
        description="Who does a single task: native, or an external CLI listed by /workers.",
    )
    agent_id: str | None = Field(
        default=None, max_length=64, description="Single mode: agent profile to use."
    )
    team: dict[AgentRole, str] | None = Field(
        default=None, description="Team mode: override which agent fills a role."
    )
    parent_run_id: str | None = Field(
        default=None, max_length=64, description="Continue this finished run."
    )
    runner_id: str | None = Field(
        default=None, max_length=64, description="Run the tools on your device runner."
    )
    context_run_ids: list[str] = Field(
        default_factory=list, max_length=5, description="Earlier runs to use as context."
    )
    workflow_id: str | None = Field(
        default=None, max_length=64, description="Team mode: workflow to run; default if omitted."
    )
    skills: list[str] = Field(
        default_factory=list, max_length=8, description="Installed skills to apply to this task."
    )
    files: list[Annotated[str, StringConstraints(min_length=1, max_length=1000)]] = Field(
        default_factory=list, max_length=20, description="Workspace files to give the agents."
    )
    uploads: list[UploadIn] = Field(
        default_factory=list, max_length=10, description="Files from the user's computer."
    )
    permissions: Permissions | None = Field(
        default=None, description="What agents may do without asking; the defaults if omitted."
    )
    workspace: str | None = Field(
        default=None,
        max_length=1000,
        description="Absolute folder, used when workspace_id is omitted; default if both are.",
    )


class RunOut(BaseModel):
    runner_id: str | None
    project_id: str
    created_by: str | None
    id: str
    task: str
    provider_id: str
    workspace: str
    mode: RunMode
    status: RunStatus
    result: str | None
    error: str | None
    created_at: datetime
    updated_at: datetime
    input_tokens: int = Field(description="Prompt tokens reported by the provider.")
    output_tokens: int = Field(description="Completion tokens reported by the provider.")
    agents: list[RunAgent]
    parent_run_id: str | None
    context_run_ids: list[str]
    workflow_id: str | None
    workflow_name: str | None
    skills: list[str]
    files: list[str]
    permissions: Permissions
    edges: list[list[str]]
    resumable: bool = Field(
        default=False,
        description="Stopped with saved progress: POST .../resume continues it.",
    )
    error_code: str | None = Field(default=None, description="Why it stopped, as a stable code.")
    suggestion: str | None = Field(default=None, description="What to do about it.")
    paused: dict[str, str | None] | None = Field(
        default=None,
        description="Set while a stopped task waits: {reason, at, until}. Status stays failed.",
    )

    @classmethod
    def from_record(cls, record: RunRecord, checkpointed: bool = False) -> RunOut:
        # Completed runs drop their checkpoint, so a stopped run with one can continue.
        stopped = record.status in (RunStatus.FAILED, RunStatus.CANCELLED)
        return cls(
            **record.model_dump(),
            resumable=checkpointed and stopped and record.runner_id is None,
            suggestion=continuation.suggestion(record.error_code),
        )


class RunEventOut(BaseModel):
    seq: int
    type: str
    data: dict[str, Any]
    created_at: datetime


class ApprovalOut(BaseModel):
    decided_by: str | None
    id: str
    run_id: str
    tool: str
    arguments: dict[str, Any]
    status: ApprovalStatus
    created_at: datetime
    decided_at: datetime | None

    @classmethod
    def from_record(cls, record: ApprovalRecord) -> ApprovalOut:
        return cls(**record.model_dump())


class ApprovalDecision(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=2000)


class InboxItemOut(ApprovalOut):
    """A pending approval with what the user needs to decide it."""

    run_task: str
    workspace: str
    run_status: RunStatus
    agent: str | None
    agent_name: str | None = None
    node: str | None
    preview: str | None = Field(description="Diff or command preview, when the tool has one.")
    approval_reason: str | None = None
    warnings: list[str] = Field(
        default_factory=list, description="Past trouble with the file, from project memory."
    )

    @classmethod
    def from_item(cls, item: InboxItem) -> InboxItemOut:
        return cls(
            **item.approval.model_dump(),
            run_task=item.run_task,
            workspace=item.workspace,
            run_status=item.run_status,
            agent=item.agent,
            agent_name=item.agent_name,
            node=item.node,
            preview=item.preview,
            approval_reason=item.approval_reason,
            warnings=list(item.warnings),
        )


class BatchDecision(ApprovalDecision):
    approval_ids: list[str] = Field(min_length=1, max_length=MAX_BATCH)


class BatchResultOut(BaseModel):
    approval_id: str
    ok: bool
    status: ApprovalStatus | None
    error: str | None


WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class WorkspaceCreate(BaseModel):
    name: WorkspaceName
    path: str = Field(min_length=1, max_length=1000)
    create_folder: bool = Field(default=False, description="Create the folder if missing.")


class WorkspaceRename(BaseModel):
    name: WorkspaceName
    is_default: bool = Field(default=False, description="Also make this the default workspace.")


class WorkspaceOut(BaseModel):
    id: str
    name: str
    path: str
    is_default: bool
    created_at: datetime
    last_used_at: datetime | None

    @classmethod
    def from_record(cls, record: WorkspaceRecord, default_path: str) -> WorkspaceOut:
        return cls(**record.model_dump(), is_default=record.path == default_path)


class DirectoryEntryOut(BaseModel):
    name: str
    path: str


class DirectoryListingOut(BaseModel):
    path: str
    parent: str | None
    directories: list[DirectoryEntryOut]
    truncated: bool


class AgentIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    role: AgentRole
    provider_id: str | None = Field(default=None, max_length=64)
    instructions: str = Field(default="", max_length=4000)
    tools: list[str] = Field(default_factory=list, max_length=30)
    max_steps: int = Field(default=25, ge=1, le=100)
    description: str = Field(default="", max_length=300)
    skills: list[str] = Field(default_factory=list, max_length=12)
    requirements: ModelRequirements = Field(default_factory=ModelRequirements)
    params: ModelParams = Field(default_factory=ModelParams)
    fallback_provider_ids: list[Annotated[str, StringConstraints(max_length=64)]] = Field(
        default_factory=list, max_length=5
    )
    tier: ModelTier = "default"

    def to_input(self) -> AgentInput:
        return AgentInput(
            self.name,
            self.role,
            self.provider_id or None,
            self.instructions,
            self.tools,
            self.max_steps,
            self.description,
            self.skills,
            self.requirements,
            self.params,
            self.fallback_provider_ids,
            self.tier,
        )


class AgentOut(BaseModel):
    id: str
    name: str
    role: AgentRole
    provider_id: str | None
    instructions: str
    tools: list[str]
    max_steps: int
    created_at: datetime
    description: str
    skills: list[str]
    requirements: ModelRequirements
    params: ModelParams
    fallback_provider_ids: list[str]
    tier: ModelTier

    @classmethod
    def from_record(cls, record: AgentRecord) -> AgentOut:
        return cls(**record.model_dump())


class AgentTestIn(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1, max_length=4000)
    instructions: str = Field(default="", max_length=4000)
    params: ModelParams = Field(default_factory=ModelParams)


class AgentTestOut(BaseModel):
    ok: bool
    latency_ms: int
    message: str
    input_tokens: int = 0
    output_tokens: int = 0


class ProviderHealthOut(BaseModel):
    provider_id: str
    status: Literal["unknown", "healthy", "degraded", "down"]
    message: str
    checked_at: datetime | None
    latency_ms: int | None
    consecutive_failures: int
    circuit_open: bool


class WorkerOut(BaseModel):
    id: str
    label: str
    # Named in AGENTFORGE_EXTERNAL_WORKERS, and found on the server's PATH.
    enabled: bool
    installed: bool
    requires: str


class TeamOut(BaseModel):
    planner: str | None = None
    executor: str | None = None
    reviewer: str | None = None


class ToolOut(BaseModel):
    name: str
    description: str
    requires_approval: bool
    integration: str | None


class GitHubConnect(BaseModel):
    token: str = Field(min_length=10, max_length=400)


class GitHubStatus(BaseModel):
    connected: bool
    login: str | None
    token_hint: str | None
    url: str = "https://github.com"


class ContinueIn(BaseModel):
    """What to change when continuing a stopped task. All optional."""

    provider_id: str | None = None
    scope: Literal["all", "failing"] = Field(
        default="all", description="Which agents get the new model or step limit."
    )
    max_steps: int | None = Field(default=None, ge=1, le=200)
    instruction: str = Field(default="", max_length=4000)
    permissions: Permissions | None = None
    accept_changes: bool = Field(
        default=False, description="Continue although files changed since the task stopped."
    )


class ContinuationStep(BaseModel):
    node: str
    name: str
    state: Literal["finished", "stopped", "pending"]


class ContinuationOut(BaseModel):
    next_retry_at: datetime | None = None
    can_continue: bool
    why_not: str | None
    error_code: str | None
    error: str | None
    suggestion: str | None
    steps: list[ContinuationStep]
    changed_files: list[str]
    changed_count: int
    folder_checked: bool = Field(description="False when changes since the stop can't be told.")
