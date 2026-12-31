"""Pause a task instead of failing it when a person or time can fix the cause, and
continue it by itself if the project allows that (ADR 0051).

A paused task keeps the status "failed", so clients that don't know pausing still work;
`run.paused` says why it waits."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from agentforge.agent.continuation import Overrides
from agentforge.identity import (
    LOCAL_PRINCIPAL,
    Principal,
    ProjectScope,
    current_principal,
    current_scope,
    scoped_key,
)
from agentforge.models import RunEvent, RunRecord, utcnow

if TYPE_CHECKING:
    from agentforge.services import Services

logger = logging.getLogger(__name__)
SETTING = "pause_policy"
TICK_S = 30.0
BACKOFF_S = 300.0

# Causes a person can fix. Anything else is a real error and fails as before.
PAUSABLE = frozenset(
    {
        "provider_quota",
        "provider_rate_limited",
        "provider_auth",
        "provider_billing",
        "provider_timeout",
        "provider_unreachable",
        "provider_circuit_open",
        "budget_exceeded",
        "step_limit",
        "paused_by_person",
    }
)
# Causes time alone can fix. Never budgets, keys, billing, step limits or a person's pause.
AUTO = frozenset(
    {
        "provider_quota",
        "provider_rate_limited",
        "provider_timeout",
        "provider_unreachable",
        "provider_circuit_open",
        "provider_http_error",
    }
)


class PausePolicy(BaseModel):
    enabled: bool = True
    auto_continue: bool = False
    max_attempts: int = Field(default=3, ge=1, le=20)
    max_hours: int = Field(default=24, ge=1, le=168)


async def policy(storage: Any) -> PausePolicy:
    stored = await storage.get_setting(scoped_key(SETTING))
    return PausePolicy.model_validate(stored) if isinstance(stored, dict) else PausePolicy()


def pause_for(code: str, retryable: bool, retry_after_s: float | None) -> dict[str, Any] | None:
    """What to record when a run stops for `code`; None when it simply fails."""
    if code not in PAUSABLE and not (code == "provider_http_error" and retryable):
        return None
    now = utcnow()
    until = now + timedelta(seconds=retry_after_s) if retry_after_s else None
    return {"reason": code, "at": now.isoformat(), "until": until.isoformat() if until else None}


def next_attempt(
    pause: dict[str, Any], events: Sequence[RunEvent], rules: PausePolicy, now: datetime
) -> bool:
    """Whether a paused run should continue by itself now."""
    at = next_retry_at(pause, events, rules, now)
    return at is not None and now >= at


def next_retry_at(
    pause: dict[str, Any], events: Sequence[RunEvent], rules: PausePolicy, now: datetime
) -> datetime | None:
    """Earliest eligible retry, shared by the scheduler and the continuation preview."""
    if not (rules.enabled and rules.auto_continue) or pause.get("reason") not in AUTO:
        return None
    # Counted since a person last continued it.
    attempts, first = 0, None
    for event in events:
        if event.type == "run.resumed":
            if event.data.get("auto"):
                attempts += 1
            else:
                attempts, first = 0, None
        elif event.type == "run.failed" and event.data.get("paused") and first is None:
            first = event.created_at
    if attempts >= rules.max_attempts:
        return None
    until = pause.get("until")
    if until:
        at = datetime.fromisoformat(until)
    else:
        at = datetime.fromisoformat(pause["at"]) + timedelta(seconds=BACKOFF_S * 2**attempts)
    if first is not None and max(now, at) - first > timedelta(hours=rules.max_hours):
        return None
    return at


class AutoContinuer:
    def __init__(self, services: Services) -> None:
        self._services = services
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(TICK_S)
            try:
                await self.tick()
            except Exception:  # a failed round must not end the watching
                logger.exception("Could not look at paused tasks")

    async def tick(self, now: datetime | None = None) -> None:
        for run in await self._services.storage.list_paused_runs():
            try:
                await self._as_starter(run, now or utcnow())
            except Exception as exc:  # one task's trouble must not stop the others
                logger.warning("Task %s did not continue by itself: %s", run.id, exc)

    async def _as_starter(self, run: RunRecord, now: datetime) -> None:
        """With the identity and current project role of whoever started the task."""
        principal = LOCAL_PRINCIPAL
        if run.created_by and run.created_by != LOCAL_PRINCIPAL.user_id:
            user = await self._services.storage.get_user(run.created_by)
            if user is None or user.disabled:
                return
            principal = Principal(user.id, user.name, is_admin=user.is_admin)
        role = (await self._services.projects.roles_of(principal)).get(run.project_id)
        if role not in ("member", "owner"):
            return
        actor = current_principal.set(principal)
        scope = current_scope.set(ProjectScope(run.project_id, role, principal.is_admin))
        try:
            rules = await policy(self._services.storage)
            events = await self._services.storage.list_events(run.id)
            if run.paused and next_attempt(run.paused, events, rules, now):
                await self.continue_run(run)
        finally:
            current_scope.reset(scope)
            current_principal.reset(actor)

    async def continue_run(self, run: RunRecord) -> None:
        from agentforge import product_owner

        saved = await self._services.storage.get_checkpoint(run.id)
        if saved is None:
            return
        delegation = bool(saved[0].get("delegation", False))
        lineup = await self._services.agents.restore(run.agents, run.edges, delegation)
        await self._services.runs.resume(
            run.id, product_owner.restrict(lineup), Overrides(changes={"auto": True})
        )
