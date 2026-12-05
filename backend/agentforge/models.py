"""Domain records shared by storage, services and the API."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class ProviderKind(StrEnum):
    OPENAI_COMPATIBLE = "openai_compatible"
    ANTHROPIC = "anthropic"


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


class ProviderRecord(BaseModel):
    id: str
    name: str
    kind: ProviderKind
    base_url: str
    model: str
    api_key: str | None = Field(default=None, repr=False)
    created_at: datetime


class RunRecord(BaseModel):
    id: str
    task: str
    provider_id: str
    workspace: str
    mode: RunMode = RunMode.SINGLE
    status: RunStatus
    result: str | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
    input_tokens: int = 0
    output_tokens: int = 0
    agents: list[RunAgent] = Field(default_factory=list)
    parent_run_id: str | None = None
    context_run_ids: list[str] = Field(default_factory=list)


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


class AgentRecord(BaseModel):
    id: str
    name: str
    role: AgentRole
    provider_id: str | None = None
    instructions: str = ""
    tools: list[str] = Field(default_factory=list)
    max_steps: int = 25
    created_at: datetime


class RunAgent(BaseModel):
    """Snapshot of who worked on a run, kept with the run for display."""

    role: str
    agent_id: str | None
    name: str
    provider_id: str
    provider_name: str
    model: str


class WorkspaceRecord(BaseModel):
    id: str
    name: str
    path: str
    created_at: datetime
    last_used_at: datetime | None = None


class ApprovalRecord(BaseModel):
    id: str
    run_id: str
    tool: str
    arguments: dict[str, Any]
    status: ApprovalStatus
    created_at: datetime
    decided_at: datetime | None = None
