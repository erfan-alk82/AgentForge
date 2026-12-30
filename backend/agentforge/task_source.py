"""Where a tracked task works. One from an issue (#204) has no specification to say it."""

from __future__ import annotations

from dataclasses import dataclass

from agentforge.models import TaskRecord
from agentforge.storage_contract import StorageBackend

SETTING_PREFIX = "quick_task"


@dataclass(frozen=True)
class QuickTask:
    workspace: str
    provider_id: str
    repo: str
    number: int


async def quick(storage: StorageBackend, task_id: str) -> QuickTask | None:
    stored = await storage.get_setting(f"{SETTING_PREFIX}:{task_id}")
    return QuickTask(**stored) if stored else None


async def workspace_of(storage: StorageBackend, task: TaskRecord) -> str | None:
    """The folder a task is for: its specification's, or the one its issue's repository has."""
    if task.spec_id:
        spec = await storage.get_spec(task.spec_id)
        return spec.workspace if spec else None
    found = await quick(storage, task.id)
    return found.workspace if found else None
