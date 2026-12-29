"""Per-provider budgets and request rates, enforced around every model call.

`GuardedProvider` wraps a provider's chat client. Before each call it:

1. stops when a daily or per-run budget (tokens or USD) is already used up,
   with a message that names the provider, the budget and how to continue;
2. waits for a free slot when the provider's requests-per-minute limit is full.

After each call it records the usage for the day (UTC) in `provider_usage`, which
the Monitoring page reads. Usage is always recorded, with or without limits.

Before a call, its input is estimated from its length (about 4 characters per
token, see `estimate_tokens`): a call whose input alone would go past a budget
is not sent. The reply's size is unknown until it arrives, so a reply can still
take a budget past its limit; the next call then stops the run. Providers' own
token counts are what gets recorded. Cost
comes from the provider's known prices (provider_registry.py); a cost budget can
only be set when those are known (see ProviderService).
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime

from agentforge.models import ProviderRecord, ProviderUsage
from agentforge.providers.base import AssistantTurn, ChatProvider, Message, ProviderError, ToolSpec
from agentforge.providers.base import Usage as CallUsage
from agentforge.providers.streaming import StreamChunk
from agentforge.storage_contract import StorageBackend

WINDOW_S = 60.0
# Rough and tokenizer-free: English text and code average 3.5-4.5 characters per token.
# Measured at ~0.3 ms for a 200k-character request (benchmarks/bench_estimate.py),
# so no Rust or tokenizer dependency is needed for this check.
CHARS_PER_TOKEN = 4
CostOf = Callable[[ProviderRecord, CallUsage], float | None]


def today() -> str:
    return datetime.now(UTC).date().isoformat()


def used_up(record: ProviderRecord, usage: ProviderUsage) -> str | None:
    """The provider's daily budget that has nothing left today, if any."""
    limits = record.limits
    if limits.tokens_per_day is not None and usage.tokens >= limits.tokens_per_day:
        return "daily token budget"
    if limits.cost_per_day is not None and usage.cost >= limits.cost_per_day:
        return "daily cost budget"
    return None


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

    def dump(self) -> dict[str, dict[str, float]]:
        return {key: used.model_dump() for key, used in self._by_provider.items()}

    def load(self, saved: dict[str, dict[str, float]]) -> None:
        """Carry on counting against per-task budgets when a task continues."""
        self._by_provider = {k: ProviderUsage.model_validate(v) for k, v in saved.items()}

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

    def __init__(
        self, storage: StorageBackend, cost_of: CostOf, limiter: RateLimiter | None = None
    ):
        self._storage = storage
        self._cost_of = cost_of
        self.limiter = limiter or RateLimiter()

    async def before(
        self, record: ProviderRecord, run: RunSpend | None, next_input: int = 0
    ) -> None:
        """Stop when a budget is used up, or when the next call's input would pass it."""
        limits = record.limits
        next_cost = self._cost_of(record, CallUsage(input_tokens=next_input)) or 0.0
        day = (await self._storage.provider_usage(today())).get(record.id, ProviderUsage())
        _check(
            record,
            "daily token budget",
            day.tokens,
            limits.tokens_per_day,
            "tokens today",
            next_input,
        )
        _check(record, "daily cost budget", day.cost, limits.cost_per_day, "USD today", next_cost)
        if run is not None:
            spent = run.of(record.id)
            _check(
                record,
                "per-task token budget",
                spent.tokens,
                limits.tokens_per_run,
                "tokens",
                next_input,
            )
            _check(
                record, "per-task cost budget", spent.cost, limits.cost_per_run, "USD", next_cost
            )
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
        await self._guard.before(self._record, self._run, estimate_tokens(messages, tools))
        turn = await self._inner.chat(messages, tools)
        await self._guard.after(self._record, turn.usage, self._run)
        return turn

    async def _stream(self, messages: list[Message]) -> AsyncIterator[StreamChunk]:
        await self._guard.before(self._record, self._run, estimate_tokens(messages, []))
        usage = CallUsage()
        try:
            async for chunk in self._inner.stream(messages):  # type: ignore[attr-defined]
                if chunk.usage is not None:
                    usage = chunk.usage
                yield chunk
        finally:
            # Count what was used even when the reader stops early.
            await self._guard.after(self._record, usage, self._run)


def estimate_tokens(messages: list[Message], tools: list[ToolSpec]) -> int:
    """Input tokens of a request, estimated from its length (no tokenizer)."""
    chars = sum(len(m.content) for m in messages)
    chars += sum(len(c.name) + len(json.dumps(c.arguments)) for m in messages for c in m.tool_calls)
    chars += sum(len(t.name) + len(t.description) + len(json.dumps(t.parameters)) for t in tools)
    return math.ceil(chars / CHARS_PER_TOKEN)


def _check(
    record: ProviderRecord,
    label: str,
    used: float,
    limit: float | None,
    unit: str,
    next_call: float = 0,
) -> None:
    if limit is None:
        return
    when = "tomorrow (UTC)" if "daily" in label else "with a new task"
    if used < limit and used + next_call > limit:
        raise ProviderError(
            "budget_exceeded",
            f"{record.name}'s {label} would be passed by the next model call "
            f"(about {_amount(next_call)} more {unit.split()[0]} for its input; "
            f"{_amount(used)} of {_amount(limit)} {unit} used). The task stopped before the "
            f"call. Raise the budget on the AI providers page, or continue {when}.",
            quota=label,
        )
    if used < limit:
        return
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
