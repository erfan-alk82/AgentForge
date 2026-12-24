"""Provider configuration management and connection testing."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from agentforge.budgets import BudgetGuard, GuardedProvider, RunSpend
from agentforge.errors import AppError, NotFoundError
from agentforge.identity import may_change_owned
from agentforge.models import (
    ModelCapabilities,
    ModelParams,
    ProviderKind,
    ProviderLimits,
    ProviderRecord,
    utcnow,
)
from agentforge.provider_health import HealthTracker, MonitoredProvider
from agentforge.provider_registry import ResolvedCapabilities, registry
from agentforge.providers import ChatProvider, Message, ProviderError, Usage, build_provider
from agentforge.providers.compaction import CompactingProvider, OnCompact, default_limit
from agentforge.providers.params import ContextLimitedProvider
from agentforge.quota import FallbackProvider, OnSwitch
from agentforge.storage_contract import StorageBackend

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
TEST_PROMPT = "Reply with the single word: OK"
MAX_TEST_REPLY_CHARS = 200
MAX_TRY_REPLY_CHARS = 8000


@dataclass(frozen=True)
class PromptResult:
    ok: bool
    latency_ms: int
    message: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ProviderInput:
    name: str
    kind: ProviderKind
    base_url: str
    model: str
    api_key: str | None
    # The user's own capability values (unknown fields stay None).
    capabilities: ModelCapabilities = field(default_factory=ModelCapabilities)
    limits: ProviderLimits = field(default_factory=ProviderLimits)
    fallback_provider_id: str | None = None


@dataclass(frozen=True)
class ConnectionTestResult:
    ok: bool
    latency_ms: int
    message: str


class ProviderService:
    def __init__(
        self,
        storage: StorageBackend,
        client: httpx.AsyncClient,
        timeout_s: float,
        *,
        in_container: bool = False,
    ) -> None:
        self._storage = storage
        self._client = client
        self._timeout_s = timeout_s
        self._in_container = in_container
        self.guard = BudgetGuard(storage, _cost_of)
        self.health = HealthTracker()

    async def list(self) -> list[ProviderRecord]:
        return await self._storage.list_providers()

    async def get(self, provider_id: str) -> ProviderRecord:
        record = await self._storage.get_provider(provider_id)
        if record is None:
            raise NotFoundError("provider_not_found", "Provider not found.")
        return record

    async def create(self, data: ProviderInput) -> ProviderRecord:
        _check_cost_budget(data)
        await self._check_fallback(data.fallback_provider_id, None)
        record = ProviderRecord(
            id=uuid.uuid4().hex,
            name=data.name,
            kind=data.kind,
            base_url=data.base_url.rstrip("/"),
            model=data.model,
            api_key=data.api_key or None,
            created_at=utcnow(),
            capabilities=data.capabilities,
            limits=data.limits,
            fallback_provider_id=data.fallback_provider_id,
        )
        return await self._storage.add_provider(record)

    async def update(
        self, provider_id: str, data: ProviderInput, *, clear_api_key: bool = False
    ) -> ProviderRecord:
        current = await self.get(provider_id)
        _check_owner(current)
        _check_cost_budget(data)
        await self._check_fallback(data.fallback_provider_id, provider_id)
        api_key = None if clear_api_key else (data.api_key or current.api_key)
        updated = current.model_copy(
            update={
                "name": data.name,
                "kind": data.kind,
                "base_url": data.base_url.rstrip("/"),
                "model": data.model,
                "api_key": api_key,
                "capabilities": data.capabilities,
                "limits": data.limits,
                "fallback_provider_id": data.fallback_provider_id,
            }
        )
        return await self._storage.update_provider(updated)

    async def _check_fallback(self, fallback_id: str | None, provider_id: str | None) -> None:
        if fallback_id is None:
            return
        if fallback_id == provider_id:
            raise AppError("invalid_fallback", "A provider can't fall back to itself.")
        if await self._storage.get_provider(fallback_id) is None:
            raise AppError("invalid_fallback", "The fallback provider doesn't exist.")

    async def share(self, provider_id: str, project_ids: list[str]) -> ProviderRecord:
        """Let the members of these projects use the key. Only its owner decides."""
        _check_owner(await self.get(provider_id))
        await self._storage.set_provider_sharing(provider_id, list(dict.fromkeys(project_ids)))
        return await self.get(provider_id)

    async def delete(self, provider_id: str) -> None:
        _check_owner(await self.get(provider_id))
        await self._storage.delete_provider(provider_id)
        self.health.forget(provider_id)

    @staticmethod
    def capabilities(record: ProviderRecord) -> ResolvedCapabilities:
        """What the provider's model can do: the user's values, then the registry."""
        return registry().resolve(record.kind, record.base_url, record.model, record.capabilities)

    def chat_provider(self, record: ProviderRecord, run: RunSpend | None = None) -> ChatProvider:
        """A chat client that respects the provider's budgets and rate (budgets.py)."""
        return GuardedProvider(self._raw_provider(record), record, self.guard, run)

    @staticmethod
    def cost(record: ProviderRecord, usage: Usage) -> float | None:
        """What a call cost in USD; None when the model's prices are unknown."""
        return _cost_of(record, usage)

    def run_provider(
        self,
        record: ProviderRecord,
        run: RunSpend,
        on_switch: OnSwitch | None = None,
        *,
        params: ModelParams | None = None,
        order: Sequence[str] = (),
        accept: Callable[[ProviderRecord], bool] = lambda _record: True,
        on_compact: OnCompact | None = None,
    ) -> ChatProvider:
        """An agent's client: its parameters, context limit, health, budgets and fallbacks."""

        def make(current: ProviderRecord) -> ChatProvider:
            monitored = MonitoredProvider(self._raw_provider(current, params), current, self.health)
            guarded: ChatProvider = GuardedProvider(monitored, current, self.guard, run)
            return self._context_limited(guarded, current, params or ModelParams(), on_compact)

        return FallbackProvider(
            record, make, self._storage.get_provider, on_switch, order=order, accept=accept
        )

    def _context_limited(
        self,
        inner: ChatProvider,
        record: ProviderRecord,
        params: ModelParams,
        on_compact: OnCompact | None,
    ) -> ChatProvider:
        """The agent's own context limit, else one from this model's window if known.

        Decided per provider: after a fallback the model, and so the window, can differ.
        """
        if params.context_limit is not None:
            if params.truncation != "summarize":
                return ContextLimitedProvider(inner, params)
            return CompactingProvider(
                inner, params.context_limit, strict=True, on_compact=on_compact
            )
        caps = self.capabilities(record).capabilities
        limit = default_limit(caps.context_window, params.max_output_tokens, caps.max_output_tokens)
        if limit is None:
            return inner
        return CompactingProvider(inner, limit, strict=False, on_compact=on_compact)

    def _raw_provider(
        self, record: ProviderRecord, params: ModelParams | None = None
    ) -> ChatProvider:
        return build_provider(record, self._client, timeout_s=self._timeout_s, params=params)

    async def test(self, provider_id: str) -> ConnectionTestResult:
        record = await self.get(provider_id)
        started = time.perf_counter()
        try:
            # Connection tests skip budgets: checking a provider must always work.
            turn = await self._raw_provider(record).chat(
                [Message(role="user", content=TEST_PROMPT)], tools=[]
            )
        except ProviderError as exc:
            message = exc.message + self._loopback_hint(record.base_url)
            return ConnectionTestResult(False, _elapsed_ms(started), message)
        reply = turn.text.strip()[:MAX_TEST_REPLY_CHARS] or "(empty reply)"
        return ConnectionTestResult(True, _elapsed_ms(started), f"Model replied: {reply}")

    async def try_prompt(
        self, provider_id: str, prompt: str, instructions: str, params: ModelParams
    ) -> PromptResult:
        """One tool-less call with the given settings, counted against the provider's budgets."""
        record = await self.get(provider_id)
        messages = [Message(role="user", content=prompt)]
        if instructions:
            messages.insert(0, Message(role="system", content=instructions))
        client = self.run_provider(
            record.model_copy(update={"fallback_provider_id": None}), RunSpend(), params=params
        )
        started = time.perf_counter()
        try:
            turn = await client.chat(messages, [])
        except ProviderError as exc:
            message = exc.message + self._loopback_hint(record.base_url)
            return PromptResult(False, _elapsed_ms(started), message)
        return PromptResult(
            True,
            _elapsed_ms(started),
            turn.text.strip()[:MAX_TRY_REPLY_CHARS] or "(empty reply)",
            turn.usage.input_tokens,
            turn.usage.output_tokens,
        )

    def _loopback_hint(self, base_url: str) -> str:
        host = urlsplit(base_url).hostname or ""
        if not self._in_container or host not in LOOPBACK_HOSTS:
            return ""
        return (
            " AgentForge is running in Docker, where 'localhost' is the AgentForge container."
            " For a model server on your computer use host.docker.internal instead, e.g."
            " http://host.docker.internal:11434/v1 for Ollama."
        )


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _cost_of(record: ProviderRecord, usage: Usage) -> float | None:
    resolved = ProviderService.capabilities(record)
    return resolved.estimate_cost(usage.input_tokens, usage.output_tokens)


def _check_owner(record: ProviderRecord) -> None:
    if not may_change_owned(record.owner_id):
        raise AppError(
            "provider_not_yours", "Only the key's owner can change this provider.", status_code=403
        )


def _check_cost_budget(data: ProviderInput) -> None:
    """A cost budget needs known prices, or it could never be enforced."""
    if not data.limits.has_cost_budget:
        return
    caps = registry().resolve(data.kind, data.base_url, data.model, data.capabilities)
    if caps.capabilities.input_price is None or caps.capabilities.output_price is None:
        raise AppError(
            "price_unknown",
            "A cost budget needs this model's prices. Set the input and output price under "
            "Set your own values, or use a token budget instead.",
        )
