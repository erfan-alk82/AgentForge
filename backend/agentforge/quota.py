"""Switching a task to a fallback provider when a quota, credit or budget runs out.

Free tiers and trial credit are never assumed to be unlimited or permanent. A
provider can name a fallback (`ProviderRecord.fallback_provider_id`); when a
model call fails because a quota is used up, the task carries on with the
fallback for the rest of that agent's work and says so in its timeline.
Fallbacks can chain (free tier -> paid -> local); each provider is tried once.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from agentforge.models import ProviderRecord
from agentforge.providers import AssistantTurn, ChatProvider, Message, ProviderError, ToolSpec

# Errors that mean "this provider can't take more calls for now" rather than a bad request.
SWITCH_CODES = frozenset(
    {"provider_quota", "provider_billing", "provider_rate_limited", "budget_exceeded"}
)

OnSwitch = Callable[[ProviderRecord, ProviderRecord, ProviderError], Awaitable[None]]


class FallbackProvider:
    """A ChatProvider that moves to the next configured provider when a quota runs out."""

    def __init__(
        self,
        record: ProviderRecord,
        make: Callable[[ProviderRecord], ChatProvider],
        resolve: Callable[[str], Awaitable[ProviderRecord | None]],
        on_switch: OnSwitch | None = None,
    ) -> None:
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
        next_id = self._record.fallback_provider_id
        if error.code not in SWITCH_CODES or next_id is None or next_id in self._tried:
            return False
        fallback = await self._resolve(next_id)
        if fallback is None:
            return False
        self._tried.add(fallback.id)
        if self._on_switch is not None:
            await self._on_switch(self._record, fallback, error)
        self._record, self._current = fallback, self._make(fallback)
        return True


def switch_reason(error: ProviderError) -> str:
    """Short text for the timeline: which quota ran out."""
    labels = {
        "provider_quota": "quota used up",
        "provider_billing": "no credit (402)",
        "provider_rate_limited": "still rate limited after retries",
        "budget_exceeded": "budget used up",
    }
    label = labels.get(error.code, error.code)
    return f"{label}: {error.quota}" if error.quota else label
