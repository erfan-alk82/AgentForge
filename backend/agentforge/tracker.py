"""The project task tracker: dependent tasks, and which of them are ready (ADR 0023)."""

from __future__ import annotations

import uuid

from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.identity import actor_name, project_for_new_rows
from agentforge.models import SpecRecord, TaskRecord, utcnow
from agentforge.storage_contract import StorageBackend


class TaskTracker:
    def __init__(self, storage: StorageBackend) -> None:
        self._storage = storage

    async def list(self) -> list[TaskRecord]:
        """Every task, after catching up with the runs working on them."""
        return [await self._follow(task) for task in await self._storage.list_tasks()]

    async def get(self, task_id: str) -> TaskRecord:
        task = await self._storage.get_task(task_id)
        if task is None:
            raise NotFoundError("task_not_found", "Task not found.")
        return await self._follow(task)

    async def ready_ids(self, tasks: list[TaskRecord]) -> set[str]:
        """Unblocked tasks: nothing left to wait for, and an approved spec."""
        done = {task.id for task in tasks if task.status == "done"}
        specs = await self._storage.list_specs(limit=1000)
        approved = {spec.id for spec in specs if spec.status == "approved"}
        return {
            task.id
            for task in tasks
            if task.status == "todo"
            and task.spec_id in approved
            and all(dependency in done for dependency in task.depends_on)
        }

    async def add(self, spec_id: str, title: str, detail: str, depends_on: list[str]) -> TaskRecord:
        if await self._storage.get_spec(spec_id) is None:
            raise NotFoundError("spec_not_found", "Specification not found.")
        known = {task.id for task in await self._storage.list_tasks()}
        if not set(depends_on) <= known:
            raise AppError("unknown_dependency", "A task it depends on doesn't exist.")
        return await self._add(spec_id, title, detail, list(dict.fromkeys(depends_on)))

    async def plan(self, spec: SpecRecord) -> None:
        """Turn an approved plan into tasks. Work already started or done is kept."""
        if spec.draft is None:
            return
        kept: dict[str, str] = {}
        for task in await self.list():
            if task.spec_id != spec.id:
                continue
            if task.status == "todo" and task.run_id is None:
                await self._storage.delete_task(task.id)
            else:
                kept[task.title] = task.id
        ids: list[str] = []
        for planned in spec.draft.tasks:
            if planned.title in kept:
                ids.append(kept[planned.title])
                continue
            after = [ids[n - 1] for n in planned.depends_on if 0 < n <= len(ids)]
            ids.append((await self._add(spec.id, planned.title, planned.detail, after)).id)

    async def save(self, task: TaskRecord, **changes: object) -> TaskRecord:
        changed = task.model_copy(update={**changes, "updated_at": utcnow()})
        await self._storage.save_task(changed)
        return changed

    async def require_ready(self, task_id: str) -> TaskRecord:
        task = await self.get(task_id)
        if task.id not in await self.ready_ids(await self.list()):
            raise ConflictError("task_not_ready", "This task is blocked or already taken.")
        return task

    async def _add(
        self, spec_id: str, title: str, detail: str, depends_on: list[str]
    ) -> TaskRecord:
        now = utcnow()
        task = TaskRecord(
            id=uuid.uuid4().hex,
            title=title,
            detail=detail,
            spec_id=spec_id,
            depends_on=depends_on,
            created_at=now,
            updated_at=now,
            project_id=project_for_new_rows(),
            created_by=actor_name(),
        )
        await self._storage.save_task(task)
        return task

    async def _follow(self, task: TaskRecord) -> TaskRecord:
        """A finished run finishes its task; a failed or lost one makes it available again."""
        if task.status != "in_progress" or task.run_id is None:
            return task
        run = await self._storage.get_run(task.run_id)
        if run is not None and not run.status.is_terminal:
            return task
        finished = run is not None and run.status.value == "completed"
        return await self.save(task, status="done" if finished else "todo")
