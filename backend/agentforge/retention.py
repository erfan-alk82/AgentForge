"""Retention rules: how long a project keeps its history (#27, ADR 0040).

Every rule is off until an owner turns it on. Nothing that is running or can still be resumed
is ever removed. `TABLE_POLICY` says what retention does with every table, so a new table
can't appear without someone deciding (a test keeps it complete).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from pydantic import BaseModel, ConfigDict, Field

from agentforge.identity import DEFAULT_PROJECT_ID, project_for_new_rows
from agentforge.models import PruneCounts, utcnow
from agentforge.storage_contract import StorageBackend

logger = logging.getLogger(__name__)

SETTING = "retention"
SWEEP_INTERVAL_S = 3600.0

# What the retention rules do with each table.
PRUNED_WITH_RUNS = "deleted with old runs"
PRUNED_WITH_CHATS = "deleted with old chats"
KEPT = "never deleted by retention"
SELF_TRIMMED = "already limited by AgentForge itself"
TABLE_POLICY: dict[str, str] = {
    "runs": PRUNED_WITH_RUNS,
    "events": PRUNED_WITH_RUNS,
    "approvals": PRUNED_WITH_RUNS,
    "run_checkpoints": PRUNED_WITH_RUNS,
    "run_turns": PRUNED_WITH_RUNS,
    "chats": PRUNED_WITH_CHATS,
    "chat_messages": PRUNED_WITH_CHATS,
    "project_events": SELF_TRIMMED,
    # The record of who did what must outlive the things it is about.
    "audit_log": KEPT,
    "providers": KEPT,
    "provider_usage": KEPT,
    # Counts and costs per model tier, without any text from the task.
    "routing_records": KEPT,
    "agents": KEPT,
    "app_settings": KEPT,
    "workflows": KEPT,
    "skills": KEPT,
    "skill_versions": KEPT,
    "skill_sources": KEPT,
    "mcp_servers": KEPT,
    "workspaces": KEPT,
    "memory_items": KEPT,
    "memory_edges": KEPT,
    "memory_history": KEPT,
    "users": KEPT,
    "sessions": KEPT,
    "projects": KEPT,
    "project_members": KEPT,
    "specs": KEPT,
    "tasks": KEPT,
    # One row per published pull request: what became of its checks.
    "ci_watches": KEPT,
    # What was deployed is kept as a record.
    "deployments": KEPT,
}

Days = int | None


class RetentionRules(BaseModel):
    """Days to keep each kind of history; None keeps it forever."""

    model_config = ConfigDict(extra="forbid")

    run_events_days: Days = Field(default=None, ge=1, le=3650)
    runs_days: Days = Field(default=None, ge=1, le=3650)
    chats_days: Days = Field(default=None, ge=1, le=3650)

    @property
    def is_off(self) -> bool:
        return self.run_events_days is None and self.runs_days is None and self.chats_days is None


def _key(project_id: str) -> str:
    return SETTING if project_id == DEFAULT_PROJECT_ID else f"{SETTING}:{project_id}"


class RetentionService:
    def __init__(self, storage: StorageBackend, interval_s: float = SWEEP_INTERVAL_S) -> None:
        self._storage = storage
        self._interval_s = interval_s
        self._task: asyncio.Task[None] | None = None

    async def rules(self, project_id: str | None = None) -> RetentionRules:
        stored = await self._storage.get_setting(_key(project_id or project_for_new_rows()))
        return RetentionRules.model_validate(stored) if stored else RetentionRules()

    async def preview(self, rules: RetentionRules) -> PruneCounts:
        """What turning these rules on would delete from the current project right now."""
        return await self._apply(project_for_new_rows(), rules, dry_run=True)

    async def save(self, rules: RetentionRules) -> PruneCounts:
        """Keep the rules and apply them at once. Returns what was deleted."""
        project = project_for_new_rows()
        await self._storage.set_setting(_key(project), rules.model_dump())
        return await self._apply(project, rules)

    async def sweep(self) -> None:
        for project in await self._storage.list_projects():
            try:
                counts = await self._apply(project.id, await self.rules(project.id))
            except Exception:  # one project's failure must not stop the others
                logger.exception("Retention failed for project %s", project.id)
                continue
            if counts.events or counts.runs or counts.chats:
                logger.info(
                    "Retention removed %d events, %d runs and %d chats from project %s",
                    counts.events,
                    counts.runs,
                    counts.chats,
                    project.id,
                )

    async def _apply(
        self, project_id: str, rules: RetentionRules, *, dry_run: bool = False
    ) -> PruneCounts:
        if rules.is_off:
            return PruneCounts()
        now = utcnow()

        def before(days: Days):  # type: ignore[no-untyped-def]
            return None if days is None else now - timedelta(days=days)

        return await self._storage.prune_history(
            project_id,
            events_before=before(rules.run_events_days),
            runs_before=before(rules.runs_days),
            chats_before=before(rules.chats_days),
            dry_run=dry_run,
        )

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
            try:
                await self.sweep()
            except Exception:  # a failed round must not end retention
                logger.exception("Retention sweep failed")
            await asyncio.sleep(self._interval_s)
