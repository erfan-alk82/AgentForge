"""Switching a task to a fallback provider when the current one can't answer.

That is: a quota, credit or budget ran out, the provider is down, or its circuit
breaker is open (provider_health.py). An agent can list its own fallbacks in order
(`AgentRecord.fallback_provider_ids`); after those, a provider can name one
(`ProviderRecord.fallback_provider_id`), and those chain. Each provider is tried once,
the task keeps the fallback for the rest of that agent's work and says so in its
timeline.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence

from agentforge.models import ProviderRecord
from agentforge.provider_health import is_outage
from agentforge.providers import AssistantTurn, ChatProvider, Message, ProviderError, ToolSpec

# Errors that mean "this provider can't take more calls for now" rather than a bad request.
SWITCH_CODES = frozenset(
    {
        "provider_quota",
        "provider_billing",
        "provider_rate_limited",
        "provider_circuit_open",
        "budget_exceeded",
    }
)

OnSwitch = Callable[[ProviderRecord, ProviderRecord, ProviderError], Awaitable[None]]


class FallbackProvider:
    """A ChatProvider that moves to the next configured provider when one can't answer."""

    def __init__(
        self,
        record: ProviderRecord,
        make: Callable[[ProviderRecord], ChatProvider],
        resolve: Callable[[str], Awaitable[ProviderRecord | None]],
        on_switch: OnSwitch | None = None,
        *,
        order: Sequence[str] = (),
        accept: Callable[[ProviderRecord], bool] = lambda _record: True,
    ) -> None:
        self._order = tuple(order)
        self._accept = accept
        self._record = record
        self._current = make(record)
        self._make = make
        self._resolve = resolve
        self._on_switch = on_switch
        self._tried = {record.id}

    @property
    def record(self) -> ProviderRecord:
        """The provider currently in use."""
        return self._record

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        while True:
            try:
                return await self._current.chat(messages, tools)
            except ProviderError as exc:
                if not await self._switch(exc):
                    raise

    async def _switch(self, error: ProviderError) -> bool:
        if error.code not in SWITCH_CODES and not is_outage(error):
            return False
        fallback = await self._next()
        if fallback is None:
            return False
        if self._on_switch is not None:
            await self._on_switch(self._record, fallback, error)
        self._record, self._current = fallback, self._make(fallback)
        return True


    async def _next(self) -> ProviderRecord | None:
        """The agent's own fallbacks first, then the current provider's."""
        for candidate in (*self._order, self._record.fallback_provider_id):
            if candidate is None or candidate in self._tried:
                continue
            self._tried.add(candidate)
            record = await self._resolve(candidate)
            if record is not None and self._accept(record):
                return record
        return None


def switch_reason(error: ProviderError) -> str:
    """Short text for the timeline: which quota ran out."""
    labels = {
        "provider_quota": "quota used up",
        "provider_billing": "no credit (402)",
        "provider_rate_limited": "still rate limited after retries",
        "budget_exceeded": "budget used up",
        "provider_circuit_open": "paused after repeated failures",
        "provider_timeout": "timed out",
        "provider_unreachable": "unreachable",
        "provider_http_error": "server error",
    }
    label = labels.get(error.code, error.code)
    return f"{label}: {error.quota}" if error.quota else label
