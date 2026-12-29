"""Domain records shared by storage, services and the API."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class ProviderKind(StrEnum):
    OPENAI_COMPATIBLE = "openai_compatible"
    ANTHROPIC = "anthropic"
    # Optional: many more providers through LiteLLM (uv sync --group litellm).
    LITELLM = "litellm"


PermissionMode = Literal["ask", "auto", "off"]


class Permissions(BaseModel):
    """What agents may do without asking (see agent/permissions.py)."""

    files: PermissionMode = "ask"
    commands: PermissionMode = "ask"
    github: PermissionMode = "ask"


class RunMode(StrEnum):
    SINGLE = "single"
    TEAM = "team"


class RunStatus(StrEnum):
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ModelCapabilities(BaseModel):
    """What a model can do; None means unknown. Prices: USD per million tokens."""

    context_window: int | None = Field(default=None, ge=1)
    max_output_tokens: int | None = Field(default=None, ge=1)
    tool_calling: bool | None = None
    vision: bool | None = None
    streaming: bool | None = None
    input_price: float | None = Field(default=None, ge=0)
    output_price: float | None = Field(default=None, ge=0)


class ProviderLimits(BaseModel):
    """Budgets and a request rate for one provider; None means no limit.

    Days are UTC. Budgets are checked before each model call, so one call can go
    past a budget; the next one stops the run (see budgets.py).
    """

    requests_per_minute: int | None = Field(default=None, ge=1, le=10_000)
    tokens_per_day: int | None = Field(default=None, ge=1)
    cost_per_day: float | None = Field(default=None, gt=0, le=100_000)
    tokens_per_run: int | None = Field(default=None, ge=1)
    cost_per_run: float | None = Field(default=None, gt=0, le=100_000)

    @property
    def has_cost_budget(self) -> bool:
        return self.cost_per_day is not None or self.cost_per_run is not None


class ProviderUsage(BaseModel):
    """Model calls made through one provider on one UTC day."""

    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    # USD, from the provider's known prices; 0 when prices are unknown.
    cost: float = 0.0

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class ProviderRecord(BaseModel):
    # The user whose key this is (users mode), and the projects they share it with.
    owner_id: str | None = None
    shared_projects: list[str] = Field(default_factory=list)
    id: str
    name: str
    kind: ProviderKind
    base_url: str
    model: str
    api_key: str | None = Field(default=None, repr=False)
    created_at: datetime
    # The user's own values; they win over the registry (provider_registry.py).
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)
    limits: ProviderLimits = Field(default_factory=ProviderLimits)
    # Used instead when this provider's quota, credit or budget runs out (quota.py).
    fallback_provider_id: str | None = None


class RunRecord(BaseModel):
    # The device whose folder the tools work in (ADR 0019); None: on the server.
    runner_id: str | None = None
    project_id: str = "default"
    # Who started it (ADR 0017); None for runs from before users existed.
    created_by: str | None = None
    id: str
    task: str
    provider_id: str
    workspace: str
    mode: RunMode = RunMode.SINGLE
    status: RunStatus
    result: str | None = None
    error: str | None = None
    # Stable reason a run stopped, e.g. "provider_quota" or "step_limit".
    error_code: str | None = None
    # Why a stopped run waits for a person or time: {reason, at, until}.
    paused: dict[str, str | None] | None = None
    created_at: datetime
    updated_at: datetime
    input_tokens: int = 0
    output_tokens: int = 0
    agents: list[RunAgent] = Field(default_factory=list)
    parent_run_id: str | None = None
    context_run_ids: list[str] = Field(default_factory=list)
    workflow_id: str | None = None
    workflow_name: str | None = None
    # Skills the user attached to this task (ids); agents' own skills are in `agents`.
    skills: list[str] = Field(default_factory=list)
    # Workspace-relative files given with the task (picked or uploaded).
    files: list[str] = Field(default_factory=list)
    permissions: Permissions = Field(default_factory=Permissions)
    # Hand-offs of the workflow as it ran: [source node, target node].
    edges: list[list[str]] = Field(default_factory=list)


class RunEvent(BaseModel):
    run_id: str
    seq: int
    type: str
    data: dict[str, Any]
    created_at: datetime


class AgentRole(StrEnum):
    PLANNER = "planner"
    EXECUTOR = "executor"
    REVIEWER = "reviewer"


class ModelRequirements(BaseModel):
    """What an agent needs from its model; used to pick a provider when none is fixed.

    Unknown capabilities don't count as met: set them on the provider to qualify it.
    """

    tool_calling: bool = False
    min_context: int | None = Field(default=None, ge=1024, le=10_000_000)
    # USD per 1M input tokens.
    max_input_price: float | None = Field(default=None, ge=0, le=1000)
    local_only: bool = False

    @property
    def is_empty(self) -> bool:
        return self == ModelRequirements()


class ModelParams(BaseModel):
    """How an agent calls its model. Unset values leave the provider's own defaults."""

    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, ge=1, le=1_000_000)
    # Estimated input tokens per request; None follows the model's context window when it
    # is known (providers/compaction.py) and otherwise sends the whole conversation.
    context_limit: int | None = Field(default=None, ge=1024, le=10_000_000)
    # What to do over the agent's own limit (providers/params.py); without one, summarise.
    truncation: Literal["drop_oldest", "trim_tool_output", "summarize", "error"] = "drop_oldest"
    # Sent only to APIs that have the setting (OpenAI-compatible, LiteLLM).
    reasoning_effort: Literal["low", "medium", "high"] | None = None


class AgentRecord(BaseModel):
    id: str
    name: str
    role: AgentRole
    provider_id: str | None = None
    instructions: str = ""
    tools: list[str] = Field(default_factory=list)
    max_steps: int = 25
    created_at: datetime
    description: str = ""
    skills: list[str] = Field(default_factory=list)
    requirements: ModelRequirements = Field(default_factory=ModelRequirements)
    params: ModelParams = Field(default_factory=ModelParams)
    # Providers to try, in order, when the agent's own provider can't answer (quota.py).
    fallback_provider_ids: list[str] = Field(default_factory=list)
    tier: ModelTier = "default"


class RunAgent(BaseModel):
    """Snapshot of who worked on a run, kept with the run for display."""

    role: str
    agent_id: str | None
    name: str
    provider_id: str
    provider_name: str
    model: str
    # Workflow node this agent filled, and its job there (team runs).
    node_id: str | None = None
    job: str = ""
    # Why this provider was chosen, when it was picked from the agent's requirements.
    selection: str | None = None
    # The tier the model was picked for; a resumed run moves up from here (ADR 0027).
    tier: ModelTier = "default"


class WorkflowNode(BaseModel):
    id: str
    agent_id: str
    job: str = ""
    # Position on the canvas; layout only, ignored by the runner.
    x: float = 0
    y: float = 0


class WorkflowEdge(BaseModel):
    source: str
    target: str


class WorkflowRecord(BaseModel):
    id: str
    name: str
    description: str = ""
    nodes: list[WorkflowNode] = Field(default_factory=list)
    edges: list[WorkflowEdge] = Field(default_factory=list)
    delegation: bool = True
    created_at: datetime
    updated_at: datetime

    @property
    def agent_ids(self) -> set[str]:
        return {node.agent_id for node in self.nodes}


class SkillRecord(BaseModel):
    """Reusable guidance (a SKILL.md) agents can follow; from the ECC catalogue or the user."""

    id: str
    name: str
    description: str
    body: str = Field(repr=False)
    # A skill source id ("ecc", a user-added source) or "custom".
    source: str
    source_url: str | None = None
    installed_at: datetime
    # The commit (GitHub sources) the skill was installed from, for update checks.
    source_ref: str | None = None
    author: str | None = None
    license: str | None = None
    # Installed at a commit or tag the user chose: update checks skip it.
    pinned: bool = False


SkillSourceKind = Literal["github", "folder", "registry"]


class SkillSourceRecord(BaseModel):
    """Where skills can be installed from: a GitHub repo, a local folder or a JSON index."""

    id: str
    name: str
    kind: SkillSourceKind
    # owner/repo, a folder path, or an index URL.
    location: str
    # GitHub only: branch, tag or commit; and the folder holding <name>/SKILL.md.
    ref: str = "main"
    path: str = "skills"
    builtin: bool = False
    created_at: datetime


class ChatRecord(BaseModel):
    """A plain conversation with a model: no tools, nothing changes on disk."""

    id: str
    title: str
    provider_id: str
    created_at: datetime
    updated_at: datetime


class ChatMessageRecord(BaseModel):
    id: str
    chat_id: str
    role: str
    content: str
    created_at: datetime
    input_tokens: int = 0
    output_tokens: int = 0


McpToolMode = Literal["off", "ask", "auto"]


class McpToolRecord(BaseModel):
    name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)
    # Every discovered tool starts "off": enabling is an explicit user choice.
    mode: McpToolMode = "off"
    # Also offered to planners and reviewers. Set by the user, never by the server.
    read_only: bool = False


class McpServerRecord(BaseModel):
    """A local MCP server (stdio). `env` values are secrets: never returned or prompted."""

    id: str
    name: str
    command: str
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict, repr=False)
    enabled: bool = True
    tools: list[McpToolRecord] = Field(default_factory=list)
    last_error: str | None = None
    # Opt-in: AgentForge records run outcomes with this server's memory tools (projectmem.py).
    record_outcomes: bool = False
    created_at: datetime
    updated_at: datetime


class WorkspaceRecord(BaseModel):
    id: str
    name: str
    path: str
    created_at: datetime
    last_used_at: datetime | None = None


class ApprovalRecord(BaseModel):
    decided_by: str | None = None
    id: str
    run_id: str
    tool: str
    arguments: dict[str, Any]
    status: ApprovalStatus
    created_at: datetime
    decided_at: datetime | None = None


class UserRecord(BaseModel):
    """Someone who signs in (users mode, ADR 0016)."""

    id: str
    name: str
    password_hash: str = Field(repr=False)
    is_admin: bool = False
    disabled: bool = False
    created_at: datetime


class SessionRecord(BaseModel):
    """A signed-in session. Only the token's hash is stored."""

    token_hash: str = Field(repr=False)
    user_id: str
    created_at: datetime
    expires_at: datetime


ProjectRole = Literal["viewer", "member", "owner"]


# A tier names how much model a job needs. Which provider serves it is project
# configuration (ADR 0024), so agents and specs never name a model.
TierName = Literal["local", "economy", "mid", "strong"]
ModelTier = Literal["default", "local", "economy", "mid", "strong"]
AskLevel = Literal["ask_first", "ask_when_unclear", "autonomous"]


PrGranularity = Literal["task", "spec"]
# "manual": a person merges. "low_risk": small changes with green checks merge by themselves.
MergePolicy = Literal["manual", "low_risk"]


class CommandRule(BaseModel):
    """A project's rule for shell commands (ADR 0034). Only `*` is special in patterns."""

    effect: Literal["allow", "deny"]
    pattern: str = Field(min_length=1, max_length=200)
    # Pattern for the folder the command runs in; empty: any folder.
    directory: str = Field(default="", max_length=300)
    # Only commands that look like they use the network. A best guess without a sandbox.
    network: bool = False


class ProjectRecord(BaseModel):
    id: str
    name: str
    created_at: datetime
    # Whether members read each other's chats and task transcripts (ADR 0020).
    share_transcripts: bool = False
    # The agent that leads every task in the project, and how (ADR 0021).
    product_owner_agent_id: str | None = None
    po_instructions: str = ""
    po_model_tier: ModelTier = "default"
    po_ask_level: AskLevel = "ask_when_unclear"
    # Which provider serves each model tier here (ADR 0024).
    tier_providers: dict[str, str] = Field(default_factory=dict)
    # Work is done only when these pass; empty: no check (ADR 0026).
    test_command: str = ""
    lint_command: str = ""
    # One pull request for each task of a spec, or one for the whole spec (ADR 0037).
    pr_granularity: PrGranularity = "task"
    # How often a failing check of a published pull request is fixed; 0: off (ADR 0043).
    ci_fix_attempts: int = 0
    command_rules: list[CommandRule] = Field(default_factory=list)
    # Who may merge a published change (ADR 0046), and paths that always wait for a person.
    merge_policy: MergePolicy = "manual"
    protected_paths: list[str] = Field(default_factory=list)


DeploymentKind = Literal["deploy", "rollback"]
DeploymentStatus = Literal["pending", "running", "succeeded", "failed", "rejected"]


class DeployConfig(BaseModel):
    """How a project deploys (ADR 0047). Kept encrypted: a webhook address can hold a token."""

    deploy_command: str = ""
    rollback_command: str = ""
    webhook: str = Field(default="", repr=False)
    # Deploy after a merge without asking.
    auto: bool = False


class Deployment(BaseModel):
    id: str
    project_id: str
    kind: DeploymentKind
    status: DeploymentStatus = "pending"
    repo: str
    sha: str
    previous_sha: str = ""
    workspace: str
    # What was (or will be) run, and whether the webhook was part of it.
    command: str = ""
    webhook: bool = False
    config_digest: str = ""
    output: str = ""
    requested_by: str = ""
    approved_by: str = ""
    created_at: datetime
    updated_at: datetime


class MemberRecord(BaseModel):
    project_id: str
    user_id: str
    name: str
    role: ProjectRole


class AuditEntry(BaseModel):
    id: int = 0
    at: datetime
    actor_id: str
    actor: str
    project_id: str
    method: str
    path: str
    status: int
    # Set for what an agent did in a task; empty for API requests (ADR 0034).
    run_id: str = ""
    agent: str = ""
    action: str = ""
    detail: str = ""
    decision: str = ""
    approved_by: str = ""
    outcome: str = ""
    duration_ms: int = 0


class ProjectEvent(BaseModel):
    """Something in a project changed (ADR 0020). Ids and states only, never content."""

    project_id: str
    seq: int
    at: datetime
    actor: str
    kind: str
    ref_id: str
    data: dict[str, Any] = Field(default_factory=dict)


SpecStatus = Literal["clarifying", "ready", "prototyping", "drafted", "approved"]


class Question(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    choices: list[str] = Field(default_factory=list, max_length=6)


class QuestionRound(BaseModel):
    questions: list[Question]
    # One per question once the owner has answered; empty until then.
    answers: list[str] = Field(default_factory=list)


class DraftTask(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(default="", max_length=2000)
    # Numbers (from 1) of earlier tasks that must be done first.
    depends_on: list[int] = Field(default_factory=list, max_length=20)
    # What it is expected to change; decides its model tier (ADR 0025).
    files: list[str] = Field(default_factory=list, max_length=50)


class SpecDraft(BaseModel):
    goal: str = Field(min_length=1, max_length=2000)
    non_goals: list[str] = Field(default_factory=list, max_length=20)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=30)
    files: list[str] = Field(default_factory=list, max_length=50)
    test_plan: str = Field(default="", max_length=4000)
    tasks: list[DraftTask] = Field(min_length=1, max_length=20)


class SpecRecord(BaseModel):
    """A request being turned into an agreed specification (ADR 0022)."""

    id: str
    title: str
    request: str
    workspace: str
    provider_id: str
    status: SpecStatus
    rounds: list[QuestionRound] = Field(default_factory=list)
    # The throwaway branch and task while a prototype is out, and what the owner said.
    prototype_branch: str | None = None
    prototype_run_id: str | None = None
    feedback: list[str] = Field(default_factory=list)
    # The committed specification: its plan, path in the repository, text and version.
    draft: SpecDraft | None = None
    path: str | None = None
    body: str = ""
    version: int = 0
    # Set by the owner's sign-off, for exactly the text they approved.
    approved_hash: str | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    project_id: str = "default"
    created_by: str | None = None


TaskStatus = Literal["todo", "in_progress", "done"]


class TaskRecord(BaseModel):
    """One piece of a project's work, small enough for one worker (ADR 0023)."""

    id: str
    title: str
    detail: str = ""
    spec_id: str
    status: TaskStatus = "todo"
    # Ids of tasks that must be done first.
    depends_on: list[str] = Field(default_factory=list)
    # Who it is meant for, and where it went.
    agent_id: str | None = None
    tier: ModelTier = "default"
    # Why it has that tier.
    tier_reason: str = ""
    # What kind of change it was planned as (routing.py), for routing telemetry.
    kind: str = ""
    # What the plan says it may touch; empty means unknown (ADR 0042).
    files: list[str] = Field(default_factory=list)
    # Its git branch and worktree, while it has them.
    branch: str = ""
    worktree: str = ""
    runner_id: str | None = None
    run_id: str | None = None
    pr_url: str = ""
    # Who holds it, until when. A claim that isn't renewed lapses.
    claimed_by: str | None = None
    lease_until: datetime | None = None
    created_at: datetime
    updated_at: datetime
    project_id: str = "default"
    created_by: str | None = None


class CiCheck(BaseModel):
    name: str
    outcome: str
    url: str = ""


class CiSummary(BaseModel):
    """Where the checks of a task's pull request stand (ADR 0043)."""

    url: str
    status: Literal["watching", "fixing", "passed", "handed_over", "closed"] = "watching"
    # pr_checks.Outcome of the watched commit.
    outcome: str = "pending"
    checks: list[CiCheck] = Field(default_factory=list)
    detail: str = ""
    attempts: int = 0
    fix_run_id: str | None = None


class CiWatch(CiSummary):
    id: str
    project_id: str
    # Who published: a fix runs as them, with their GitHub token.
    user_id: str
    task_id: str
    repo: str
    number: int
    branch: str
    # The only commit that is acted on.
    head_sha: str
    # When that commit was first watched.
    since: datetime
    next_check_at: datetime
    interval_s: int
    created_at: datetime
    updated_at: datetime


class PruneCounts(BaseModel):
    """What a retention rule removes (or would remove)."""

    events: int = 0
    runs: int = 0
    chats: int = 0
    chat_messages: int = 0


class ImportBundle(BaseModel):
    """Records from an export, validated and given new ids, ready to be saved together."""

    skills: list[SkillRecord] = Field(default_factory=list)
    agents: list[AgentRecord] = Field(default_factory=list)
    workflows: list[WorkflowRecord] = Field(default_factory=list)
    chats: list[ChatRecord] = Field(default_factory=list)
    messages: list[ChatMessageRecord] = Field(default_factory=list)
    runs: list[RunRecord] = Field(default_factory=list)
    events: list[RunEvent] = Field(default_factory=list)
    # Settings to replace, by their stored key.
    settings: dict[str, Any] = Field(default_factory=dict)


class RoutingRecord(BaseModel):
    """What one run used on one tier's model, and how it ended (ADR 0032)."""

    run_id: str
    # The task's kind (routing.py); empty for a run that isn't a planned task.
    kind: str = ""
    tier: ModelTier
    provider_id: str
    provider_name: str
    model: str
    # An agent that changes things; planners and reviewers only add cost.
    worker: bool
    input_tokens: int = 0
    output_tokens: int = 0
    # USD; None when the model's prices are unknown.
    cost: float | None = None
    # Tries at finishing on this model: failed checks, plus the one that passed.
    attempts: int = 0
    passed: bool
    # Whether the project's checks ran on the work.
    checked: bool
    run_completed: bool
    created_at: datetime
    project_id: str = "default"
