"""Provider health: what recent calls and periodic probes say, plus a circuit breaker.

Health is kept in memory and rebuilt after a restart. Two things feed it:

- every model call a task makes (success or failure);
- a periodic probe that lists the provider's models, which costs no tokens.

After `FAILURE_THRESHOLD` outage-like failures in a row the circuit opens: calls are
refused at once (so a fallback can take over) until `OPEN_FOR_S` has passed. Then one
call is let through to see whether the provider is back.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import httpx

from agentforge.models import ProviderKind, ProviderRecord, utcnow
from agentforge.providers import AssistantTurn, ChatProvider, Message, ProviderError, ToolSpec
from agentforge.providers.anthropic import ANTHROPIC_VERSION
from agentforge.storage_contract import StorageBackend

logger = logging.getLogger(__name__)

FAILURE_THRESHOLD = 3
OPEN_FOR_S = 60.0
PROBE_TIMEOUT_S = 10.0

Status = Literal["unknown", "healthy", "degraded", "down"]


def is_outage(error: ProviderError) -> bool:
    """Whether an error says the provider is unavailable, as opposed to a bad request."""
    if error.code in ("provider_timeout", "provider_unreachable"):
        return True
    return error.code == "provider_http_error" and error.retryable


@dataclass
class _State:
    failures: int = 0
    opened_at: float | None = None
    trial_running: bool = False
    message: str = ""
    checked_at: datetime | None = None
    latency_ms: int | None = None
    seen: bool = False


@dataclass(frozen=True)
class Health:
    status: Status
    message: str
    checked_at: datetime | None
    latency_ms: int | None
    consecutive_failures: int
    circuit_open: bool


class HealthTracker:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._states: dict[str, _State] = {}

    def acquire(self, provider: ProviderRecord) -> None:
        """Raise if the provider's circuit is open; otherwise allow one call."""
        state = self._states.get(provider.id)
        if state is None or state.opened_at is None:
            return
        remaining = OPEN_FOR_S - (self._clock() - state.opened_at)
        if remaining > 0 or state.trial_running:
            wait = f" Trying again in about {max(1, round(remaining))} s." if remaining > 0 else ""
            raise ProviderError(
                "provider_circuit_open",
                f"{provider.name} failed {state.failures} times in a row and is paused.{wait}",
            )
        state.trial_running = True

    def release(self, provider_id: str) -> None:
        """A call ended without saying anything about health (e.g. it was cancelled)."""
        state = self._states.get(provider_id)
        if state is not None:
            state.trial_running = False

    def success(self, provider_id: str, latency_ms: int | None = None) -> None:
        state = self._states.setdefault(provider_id, _State())
        state.failures = 0
        state.opened_at = None
        state.trial_running = False
        state.message = ""
        state.seen = True
        state.checked_at = utcnow()
        state.latency_ms = latency_ms

    def failure(self, provider_id: str, message: str) -> None:
        state = self._states.setdefault(provider_id, _State())
        state.failures += 1
        state.trial_running = False
        state.message = message
        state.seen = True
        state.checked_at = utcnow()
        state.latency_ms = None
        if state.failures >= FAILURE_THRESHOLD:
            state.opened_at = self._clock()

    def forget(self, provider_id: str) -> None:
        self._states.pop(provider_id, None)

    def get(self, provider_id: str) -> Health:
        state = self._states.get(provider_id)
        if state is None or not state.seen:
            return Health("unknown", "", None, None, 0, False)
        status: Status = "healthy"
        if state.failures >= FAILURE_THRESHOLD:
            status = "down"
        elif state.failures:
            status = "degraded"
        return Health(
            status,
            state.message,
            state.checked_at,
            state.latency_ms,
            state.failures,
            state.opened_at is not None and self._clock() - state.opened_at < OPEN_FOR_S,
        )


class MonitoredProvider:
    """A ChatProvider that reports every call to the tracker and honours its circuit."""

    def __init__(self, inner: ChatProvider, record: ProviderRecord, tracker: HealthTracker) -> None:
        self._inner = inner
        self._record = record
        self._tracker = tracker

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        self._tracker.acquire(self._record)
        started = time.perf_counter()
        try:
            turn = await self._inner.chat(messages, tools)
        except ProviderError as exc:
            if is_outage(exc):
                self._tracker.failure(self._record.id, exc.message)
            raise
        finally:
            self._tracker.release(self._record.id)
        self._tracker.success(self._record.id, round((time.perf_counter() - started) * 1000))
        return turn


async def probe(client: httpx.AsyncClient, record: ProviderRecord, tracker: HealthTracker) -> None:
    """Check one provider by listing its models. Records the result in `tracker`."""
    base = record.base_url.rstrip("/")
    if record.kind is ProviderKind.ANTHROPIC:
        url = f"{base}/v1/models"
        headers = {"x-api-key": record.api_key or "", "anthropic-version": ANTHROPIC_VERSION}
    elif record.kind is ProviderKind.OPENAI_COMPATIBLE:
        url = f"{base}/models"
        headers = {"Authorization": f"Bearer {record.api_key}"} if record.api_key else {}
    else:
        return  # no token-free endpoint we can rely on: health comes from real calls only

    started = time.perf_counter()
    try:
        response = await client.get(url, headers=headers, timeout=PROBE_TIMEOUT_S)
    except httpx.HTTPError as exc:
        tracker.failure(record.id, f"Could not reach the provider ({type(exc).__name__}).")
        return
    status = response.status_code
    if status >= 500:
        tracker.failure(record.id, f"The provider returned HTTP {status}.")
    elif status in (401, 403):
        tracker.failure(record.id, f"Authentication failed ({status}). Check the API key.")
    else:
        # Any other answer (including 404 from servers without /models) means it is up.
        tracker.success(record.id, round((time.perf_counter() - started) * 1000))


class HealthMonitor:
    """Probes every configured provider on an interval, in the background."""

    def __init__(
        self,
        storage: StorageBackend,
        client: httpx.AsyncClient,
        tracker: HealthTracker,
        interval_s: float,
    ) -> None:
        self._storage = storage
        self._client = client
        self._tracker = tracker
        self._interval_s = interval_s
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._interval_s > 0 and self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def check_all(self) -> None:
        providers = await self._storage.list_providers()
        await asyncio.gather(*(probe(self._client, p, self._tracker) for p in providers))

    async def _loop(self) -> None:
        while True:
            try:
                await self.check_all()
            except Exception:  # a failed round must not end monitoring
                logger.exception("Provider health check failed")
            await asyncio.sleep(self._interval_s)
