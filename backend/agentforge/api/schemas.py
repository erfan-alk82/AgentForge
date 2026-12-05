"""Request and response schemas for the public HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from agentforge.models import ProviderKind, ProviderRecord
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
