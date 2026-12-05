"""Request and response schemas for the public HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from agentforge.models import (
    ApprovalRecord,
    ApprovalStatus,
    ProviderKind,
    ProviderRecord,
    RunMode,
    RunRecord,
    RunStatus,
    WorkspaceRecord,
)
from agentforge.provider_service import ProviderInput

API_KEY_HINT_CHARS = 4


def _http_url(value: str) -> str:
    if not value.startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    return value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
BaseUrl = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=8, max_length=500),
    AfterValidator(_http_url),
]
ApiKey = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class HealthResponse(BaseModel):
    status: Literal["ok"]


class StatusResponse(BaseModel):
    version: str
    provider_count: int
    default_workspace: str
    in_container: bool = Field(description="True when the API runs inside Docker.")
    workspace_roots: list[str] = Field(description="Folders workspaces must live in, if any.")


class ProviderCreate(BaseModel):
    name: Name
    kind: ProviderKind
    base_url: BaseUrl
    model: ModelId
    api_key: ApiKey | None = None

    def to_input(self) -> ProviderInput:
        return ProviderInput(self.name, self.kind, self.base_url, self.model, self.api_key)


class ProviderUpdate(ProviderCreate):
    """`api_key` omitted keeps the stored key; `clear_api_key` removes it."""

    clear_api_key: bool = False


class ProviderOut(BaseModel):
    id: str
    name: str
    kind: ProviderKind
    base_url: str
    model: str
    has_api_key: bool
    api_key_hint: str | None = Field(description="Last characters of the key, never the key.")
    created_at: datetime

    @classmethod
    def from_record(cls, record: ProviderRecord) -> ProviderOut:
        key = record.api_key
        hint = f"…{key[-API_KEY_HINT_CHARS:]}" if key and len(key) > 8 else None
        return cls(
            id=record.id,
            name=record.name,
            kind=record.kind,
            base_url=record.base_url,
            model=record.model,
            has_api_key=bool(key),
            api_key_hint=hint,
            created_at=record.created_at,
        )


class ConnectionTestOut(BaseModel):
    ok: bool
    latency_ms: int
    message: str


Task = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]


class RunCreate(BaseModel):
    task: Task
    provider_id: str = Field(min_length=1, max_length=64)
    mode: RunMode = Field(
        default=RunMode.SINGLE, description="single agent, or a planner/executor/reviewer team"
    )
    workspace_id: str | None = Field(default=None, max_length=64)
    workspace: str | None = Field(
        default=None,
        max_length=1000,
        description="Absolute folder, used when workspace_id is omitted; default if both are.",
    )


class RunOut(BaseModel):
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

    @classmethod
    def from_record(cls, record: RunRecord) -> RunOut:
        return cls(**record.model_dump())


class RunEventOut(BaseModel):
    seq: int
    type: str
    data: dict[str, Any]
    created_at: datetime


class ApprovalOut(BaseModel):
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


WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class WorkspaceCreate(BaseModel):
    name: WorkspaceName
    path: str = Field(min_length=1, max_length=1000)
    create_folder: bool = Field(default=False, description="Create the folder if missing.")


class WorkspaceRename(BaseModel):
    name: WorkspaceName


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
