"""The project task tracker: dependent tasks, and which of them are ready (ADR 0023)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from pathlib import Path

from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.gitops import git
from agentforge.identity import actor_name, project_for_new_rows
from agentforge.models import ModelTier, SpecRecord, TaskRecord, utcnow
from agentforge.routing import KIND_TIERS, classify
from agentforge.storage_contract import StorageBackend

# Renewed while the task's run is alive; otherwise the claim lapses.
LEASE = timedelta(minutes=10)


def held(task: TaskRecord, now: datetime) -> bool:
    return task.claimed_by is not None and task.lease_until is not None and task.lease_until > now


async def _repository_files(workspace: str) -> list[str]:
    try:
        return (await git(Path(workspace), "ls-files")).splitlines()
    except AppError:
        return []  # Without a listing, a file simply counts as untested.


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
        """Tasks to offer: unblocked, with an approved spec and nobody holding them."""
        now = utcnow()
        return self._unblocked(tasks, await self._approved()) - {
            task.id for task in tasks if held(task, now)
        }

    async def _approved(self) -> set[str]:
        specs = await self._storage.list_specs(limit=1000)
        return {spec.id for spec in specs if spec.status == "approved"}

    def _unblocked(self, tasks: list[TaskRecord], approved: set[str]) -> set[str]:
        done = {task.id for task in tasks if task.status == "done"}
        return {
            task.id
            for task in tasks
            if task.status == "todo"
            and (not task.spec_id or task.spec_id in approved)
            and all(dependency in done for dependency in task.depends_on)
        }

    async def add(self, spec_id: str, title: str, detail: str, depends_on: list[str]) -> TaskRecord:
        if await self._storage.get_spec(spec_id) is None:
            raise NotFoundError("spec_not_found", "Specification not found.")
        known = {task.id for task in await self._storage.list_tasks()}
        if not set(depends_on) <= known:
            raise AppError("unknown_dependency", "A task it depends on doesn't exist.")
        return await self._add(spec_id, title, detail, list(dict.fromkeys(depends_on)))

    async def add_without_spec(self, title: str, detail: str, depends_on: list[str]) -> TaskRecord:
        """A task straight from an issue (#204). Tasks with a specification come from `add`."""
        return await self._add("", title, detail, depends_on)

    async def plan(self, spec: SpecRecord) -> None:
        """Turn an approved plan into tasks. Work already started or done is kept."""
        if spec.draft is None:
            return
        kept: dict[str, str] = {}
        for task in await self.list():
            if task.spec_id != spec.id:
                continue
            if task.status == "todo" and task.run_id is None and task.claimed_by is None:
                await self._storage.delete_task(task.id)
            else:
                kept[task.title] = task.id
        repository = await _repository_files(spec.workspace)
        ids: list[str] = []
        for planned in spec.draft.tasks:
            if planned.title in kept:
                ids.append(kept[planned.title])
                continue
            after = [ids[n - 1] for n in planned.depends_on if 0 < n <= len(ids)]
            kind, why = classify(planned.files, repository)
            routed = (kind, KIND_TIERS[kind], why)
            added = await self._add(
                spec.id, planned.title, planned.detail, after, routed, planned.files
            )
            ids.append(added.id)

    async def save(self, task: TaskRecord, **changes: object) -> TaskRecord:
        changed = task.model_copy(update={**changes, "updated_at": utcnow()})
        await self._storage.save_task(changed)
        return changed

    async def claim(self, task_id: str, holder: str, *, start: bool = False) -> TaskRecord:
        """Take an unblocked task, or raise. Claiming your own again renews the lease."""
        task = await self.get(task_id)
        if task.id not in self._unblocked(await self.list(), await self._approved()):
            raise ConflictError("task_not_ready", "This task is blocked or already started.")
        if not await self._storage.claim_task(task.id, holder, utcnow() + LEASE, start=start):
            raise ConflictError("task_claimed", "Someone else holds this task.")
        return await self.get(task_id)

    async def release(self, task: TaskRecord) -> TaskRecord:
        if task.status == "in_progress" and task.run_id is not None:
            raise ConflictError("task_running", "Cancel the task's run first.")
        if task.status == "in_progress":
            await self.save(task, status="todo")
        await self._storage.release_task(task.id)
        return await self.get(task.id)

    async def _add(
        self,
        spec_id: str,
        title: str,
        detail: str,
        depends_on: list[str],
        routed: tuple[str, ModelTier, str] = ("", "default", ""),
        files: list[str] | None = None,
    ) -> TaskRecord:
        now = utcnow()
        task = TaskRecord(
            id=uuid.uuid4().hex,
            title=title,
            detail=detail,
            spec_id=spec_id,
            depends_on=depends_on,
            kind=routed[0],
            tier=routed[1],
            tier_reason=routed[2],
            files=list(files or []),
            created_at=now,
            updated_at=now,
            project_id=project_for_new_rows(),
            created_by=actor_name(),
        )
        await self._storage.save_task(task)
        return task

    async def _follow(self, task: TaskRecord) -> TaskRecord:
        """A finished run finishes its task; a failed or lost one makes it available again."""
        if task.status != "in_progress":
            return task
        now = utcnow()
        if task.run_id is None:
            # A start that never got as far as its run is freed when its claim lapses.
            return task if held(task, now) else await self.save(task, status="todo")
        run = await self._storage.get_run(task.run_id)
        if run is not None and not run.status.is_terminal:
            if task.lease_until is None or task.lease_until < now + LEASE / 2:
                await self._storage.renew_task(task.id, now + LEASE)
            return task
        finished = run is not None and run.status.value == "completed"
        saved = await self.save(task, status="done" if finished else "todo", run_id=task.run_id)
        await self._storage.release_task(task.id)
        return saved.model_copy(update={"claimed_by": None, "lease_until": None})
