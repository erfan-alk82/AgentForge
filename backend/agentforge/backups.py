"""Scheduled database backups (#27, ADR 0040).

Off by default. A backup is a copy of the SQLite file in the data folder, made while the app
runs with `db_upgrade`'s online copy. Only files this schedule made are ever removed. For
PostgreSQL nothing is run or bundled: its own tools do that job.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field

from agentforge import db_upgrade
from agentforge.config import Settings
from agentforge.errors import AppError
from agentforge.models import utcnow
from agentforge.storage_contract import StorageBackend

logger = logging.getLogger(__name__)

SCHEDULE_SETTING = "backup_schedule"
STATUS_SETTING = "backup_status"
TICK_S = 60.0
POSTGRESQL_REASON = (
    "AgentForge doesn't back up PostgreSQL. Use pg_dump, or your database host's backups."
)


class BackupSchedule(BaseModel):
    """How often to back up (None: never) and how many of those backups to keep."""

    model_config = ConfigDict(extra="forbid")

    every_hours: int | None = Field(default=None, ge=1, le=720)
    keep: int = Field(default=7, ge=1, le=100)


class BackupStatus(BaseModel):
    """The last attempt, and when one last worked."""

    at: datetime | None = None
    ok: bool | None = None
    file: str | None = None
    error: str | None = None
    last_success_at: datetime | None = None


class BackupState(BaseModel):
    supported: bool
    reason: str = ""
    folder: str = ""
    schedule: BackupSchedule = Field(default_factory=BackupSchedule)
    last: BackupStatus = Field(default_factory=BackupStatus)


class BackupService:
    def __init__(self, storage: StorageBackend, settings: Settings) -> None:
        self._storage = storage
        self._settings = settings
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None

    @property
    def supported(self) -> bool:
        return not self._settings.database_url.strip()

    async def schedule(self) -> BackupSchedule:
        stored = await self._storage.get_setting(SCHEDULE_SETTING)
        return BackupSchedule.model_validate(stored) if stored else BackupSchedule()

    async def status(self) -> BackupStatus:
        stored = await self._storage.get_setting(STATUS_SETTING)
        return BackupStatus.model_validate(stored) if stored else BackupStatus()

    async def state(self) -> BackupState:
        if not self.supported:
            return BackupState(supported=False, reason=POSTGRESQL_REASON)
        return BackupState(
            supported=True,
            folder=str(self._settings.db_path.parent / db_upgrade.BACKUP_DIR),
            schedule=await self.schedule(),
            last=await self.status(),
        )

    async def save(self, schedule: BackupSchedule) -> BackupState:
        self._require_supported()
        await self._storage.set_setting(SCHEDULE_SETTING, schedule.model_dump())
        return await self.state()

    async def back_up(self) -> BackupState:
        """Back up now. A failure is recorded and raised."""
        self._require_supported()
        async with self._lock:
            previous = await self.status()
            keep = (await self.schedule()).keep
            now = utcnow()
            try:
                target = await asyncio.to_thread(
                    db_upgrade.scheduled_backup, self._settings.db_path, keep
                )
            except Exception as exc:  # disk full, no permission, a damaged database
                logger.exception("Backup failed")
                error = f"{type(exc).__name__}: {exc}"[:500]
                failed = previous.model_copy(
                    update={"at": now, "ok": False, "file": None, "error": error}
                )
                await self._record(failed)
                raise AppError("backup_failed", f"The backup failed. {error}", 500) from exc
            done = BackupStatus(at=now, ok=True, file=target.name, last_success_at=now)
            await self._record(done)
        return await self.state()

    async def run_if_due(self) -> None:
        if not self.supported:
            return
        every = (await self.schedule()).every_hours
        if every is None:
            return
        last = (await self.status()).at
        if last is None or utcnow() - last >= timedelta(hours=every):
            await self.back_up()

    async def _record(self, status: BackupStatus) -> None:
        await self._storage.set_setting(STATUS_SETTING, status.model_dump(mode="json"))

    def _require_supported(self) -> None:
        if not self.supported:
            raise AppError("backup_unsupported", POSTGRESQL_REASON)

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
                await self.run_if_due()
            except AppError:
                pass  # already recorded and logged; the next due time tries again
            except Exception:  # a failed round must not end the schedule
                logger.exception("Scheduled backup check failed")
            await asyncio.sleep(TICK_S)
