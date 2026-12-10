"""Per-provider budgets and request rates, enforced around every model call.

`GuardedProvider` wraps a provider's chat client. Before each call it:

1. stops when a daily or per-run budget (tokens or USD) is already used up,
   with a message that names the provider, the budget and how to continue;
2. waits for a free slot when the provider's requests-per-minute limit is full.

After each call it records the usage for the day (UTC) in `provider_usage`, which
the Monitoring page reads. Usage is always recorded, with or without limits.

Budgets are checked before a call because the size of a reply is unknown until
it arrives, so one call can go past a budget; the next one stops the run. Cost
comes from the provider's known prices (provider_registry.py); a cost budget can
only be set when those are known (see ProviderService).
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime

from agentforge.models import ProviderRecord, ProviderUsage
from agentforge.providers.base import AssistantTurn, ChatProvider, Message, ProviderError, ToolSpec
from agentforge.providers.base import Usage as CallUsage
from agentforge.providers.streaming import StreamChunk
from agentforge.storage import Storage

WINDOW_S = 60.0
CostOf = Callable[[ProviderRecord, CallUsage], float | None]


def today() -> str:
    return datetime.now(UTC).date().isoformat()


class RateLimiter:
    """Sliding one-minute window of request start times, per provider."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._clock = clock
        self._sleep = sleep
        self._starts: dict[str, deque[float]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def acquire(self, key: str, per_minute: int) -> float:
        """Wait until a request may start; returns the seconds waited."""
        starts = self._starts.setdefault(key, deque())
        waited = 0.0
        async with self._locks.setdefault(key, asyncio.Lock()):
            while True:
                now = self._clock()
                while starts and now - starts[0] >= WINDOW_S:
                    starts.popleft()
                if len(starts) < per_minute:
                    starts.append(now)
                    return waited
                pause = WINDOW_S - (now - starts[0])
                waited += pause
                await self._sleep(pause)


class RunSpend:
    """What one run has used per provider, for per-run budgets."""

    def __init__(self) -> None:
        self._by_provider: dict[str, ProviderUsage] = {}

    def of(self, provider_id: str) -> ProviderUsage:
        return self._by_provider.get(provider_id, ProviderUsage())

    def add(self, provider_id: str, usage: CallUsage, cost: float) -> None:
        current = self.of(provider_id)
        self._by_provider[provider_id] = ProviderUsage(
            requests=current.requests + 1,
            input_tokens=current.input_tokens + usage.input_tokens,
            output_tokens=current.output_tokens + usage.output_tokens,
            cost=current.cost + cost,
        )


class BudgetGuard:
    """Shared by every provider client; holds the rate windows and the usage store."""

    def __init__(self, storage: Storage, cost_of: CostOf, limiter: RateLimiter | None = None):
        self._storage = storage
        self._cost_of = cost_of
        self.limiter = limiter or RateLimiter()

    async def before(self, record: ProviderRecord, run: RunSpend | None) -> None:
        limits = record.limits
        day = (await self._storage.provider_usage(today())).get(record.id, ProviderUsage())
        _check(record, "daily token budget", day.tokens, limits.tokens_per_day, "tokens today")
        _check(record, "daily cost budget", day.cost, limits.cost_per_day, "USD today")
        if run is not None:
            spent = run.of(record.id)
            _check(record, "per-task token budget", spent.tokens, limits.tokens_per_run, "tokens")
            _check(record, "per-task cost budget", spent.cost, limits.cost_per_run, "USD")
        if limits.requests_per_minute:
            await self.limiter.acquire(record.id, limits.requests_per_minute)

    async def after(self, record: ProviderRecord, usage: CallUsage, run: RunSpend | None) -> None:
        cost = self._cost_of(record, usage) or 0.0
        await self._storage.add_provider_usage(
            record.id, today(), usage.input_tokens, usage.output_tokens, cost
        )
        if run is not None:
            run.add(record.id, usage, cost)


class GuardedProvider:
    """A ChatProvider that respects the provider's budgets and request rate."""

    def __init__(
        self,
        inner: ChatProvider,
        record: ProviderRecord,
        guard: BudgetGuard,
        run: RunSpend | None = None,
    ) -> None:
        self._inner = inner
        self._record = record
        self._guard = guard
        self._run = run
        # Keep streaming available exactly when the wrapped provider streams.
        if callable(getattr(inner, "stream", None)):
            self.stream = self._stream

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        await self._guard.before(self._record, self._run)
        turn = await self._inner.chat(messages, tools)
        await self._guard.after(self._record, turn.usage, self._run)
        return turn

    async def _stream(self, messages: list[Message]) -> AsyncIterator[StreamChunk]:
        await self._guard.before(self._record, self._run)
        usage = CallUsage()
        try:
            async for chunk in self._inner.stream(messages):  # type: ignore[attr-defined]
                if chunk.usage is not None:
                    usage = chunk.usage
                yield chunk
        finally:
            # Count what was used even when the reader stops early.
            await self._guard.after(self._record, usage, self._run)


def _check(record: ProviderRecord, label: str, used: float, limit: float | None, unit: str) -> None:
    if limit is None or used < limit:
        return
    when = "tomorrow (UTC)" if "daily" in label else "with a new task"
    raise ProviderError(
        "budget_exceeded",
        f"{record.name}'s {label} is used up ({_amount(used)} of {_amount(limit)} {unit}). "
        f"The task stopped before the next model call. Raise the budget on the AI providers "
        f"page, or continue {when}.",
        quota=label,
    )


def _amount(value: float) -> str:
    return (
        f"{value:,.2f}" if isinstance(value, float) and not value.is_integer() else f"{value:,.0f}"
    )
