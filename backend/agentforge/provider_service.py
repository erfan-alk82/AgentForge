"""Provider configuration management and connection testing."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

import httpx

from agentforge.errors import NotFoundError
from agentforge.models import ProviderKind, ProviderRecord, utcnow
from agentforge.providers import ChatProvider, Message, ProviderError, build_provider
from agentforge.storage import Storage

TEST_PROMPT = "Reply with the single word: OK"
MAX_TEST_REPLY_CHARS = 200


@dataclass(frozen=True)
class ProviderInput:
    name: str
    kind: ProviderKind
    base_url: str
    model: str
    api_key: str | None


@dataclass(frozen=True)
class ConnectionTestResult:
    ok: bool
    latency_ms: int
    message: str


class ProviderService:
    def __init__(self, storage: Storage, client: httpx.AsyncClient, timeout_s: float) -> None:
        self._storage = storage
        self._client = client
        self._timeout_s = timeout_s

    async def list(self) -> list[ProviderRecord]:
        return await self._storage.list_providers()

    async def get(self, provider_id: str) -> ProviderRecord:
        record = await self._storage.get_provider(provider_id)
        if record is None:
            raise NotFoundError("provider_not_found", "Provider not found.")
        return record

    async def create(self, data: ProviderInput) -> ProviderRecord:
        record = ProviderRecord(
            id=uuid.uuid4().hex,
            name=data.name,
            kind=data.kind,
            base_url=data.base_url.rstrip("/"),
            model=data.model,
            api_key=data.api_key or None,
            created_at=utcnow(),
        )
        return await self._storage.add_provider(record)

    async def update(
        self, provider_id: str, data: ProviderInput, *, clear_api_key: bool = False
    ) -> ProviderRecord:
        current = await self.get(provider_id)
        api_key = None if clear_api_key else (data.api_key or current.api_key)
        updated = current.model_copy(
            update={
                "name": data.name,
                "kind": data.kind,
                "base_url": data.base_url.rstrip("/"),
                "model": data.model,
                "api_key": api_key,
            }
        )
        return await self._storage.update_provider(updated)

    async def delete(self, provider_id: str) -> None:
        await self.get(provider_id)
        await self._storage.delete_provider(provider_id)

    def chat_provider(self, record: ProviderRecord) -> ChatProvider:
        return build_provider(record, self._client, timeout_s=self._timeout_s)

    async def test(self, provider_id: str) -> ConnectionTestResult:
        record = await self.get(provider_id)
        started = time.perf_counter()
        try:
            turn = await self.chat_provider(record).chat(
                [Message(role="user", content=TEST_PROMPT)], tools=[]
            )
        except ProviderError as exc:
            return ConnectionTestResult(False, _elapsed_ms(started), exc.message)
        reply = turn.text.strip()[:MAX_TEST_REPLY_CHARS] or "(empty reply)"
        return ConnectionTestResult(True, _elapsed_ms(started), f"Model replied: {reply}")


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
