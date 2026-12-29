"""The SQL implementation of the storage contract, for SQLite and PostgreSQL.

Calls run in a worker thread so the event loop is never blocked. The SQL is written once, with
`?` placeholders and the subset of SQL both databases accept (ADR 0015); `database.py` adapts it
to the driver, and `schema.py` / `migrations.py` own the tables.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

from agentforge import db_upgrade, migrations
from agentforge.config import Settings
from agentforge.database import (
    POSTGRESQL,
    Database,
    PostgresDatabase,
    Row,
    SqliteDatabase,
    Transaction,
    upsert,
)
from agentforge.db_config import database_target
from agentforge.erase_plan import erase_plan
from agentforge.errors import ConflictError
from agentforge.identity import (
    actor_name,
    current_project,
    may_use_owned,
    project_for_new_rows,
    session_user,
)
from agentforge.memory.models import (
    MemoryChange,
    MemoryEdge,
    MemoryItem,
    MemorySource,
    MemoryStatus,
)
from agentforge.models import (
    AgentRecord,
    ApprovalRecord,
    ApprovalStatus,
    AuditEntry,
    ChatMessageRecord,
    ChatRecord,
    CiWatch,
    Deployment,
    ImportBundle,
    McpServerRecord,
    MemberRecord,
    Permissions,
    ProjectEvent,
    ProjectRecord,
    ProviderRecord,
    ProviderUsage,
    PruneCounts,
    RoutingRecord,
    RunAgent,
    RunEvent,
    RunRecord,
    RunStatus,
    SessionRecord,
    SkillRecord,
    SkillSourceRecord,
    SpecRecord,
    TaskRecord,
    UserRecord,
    WorkflowRecord,
    WorkspaceRecord,
    utcnow,
)
from agentforge.schema import COLUMN_MIGRATIONS
from agentforge.secretbox import SecretBox, is_sealed
from agentforge.storage_contract import INTERRUPTED, RUN_LIST_LIMIT, StorageBackend

T = TypeVar("T")
ACTIVE_STATUSES = (RunStatus.RUNNING.value, RunStatus.AWAITING_APPROVAL.value)
# Two writers can pick the same next event number; the loser tries again.
logger = logging.getLogger(__name__)

EVENT_ATTEMPTS = 5
# The event that ends a run's stream. Retention keeps it, so an old run still opens.
CLOSING_EVENTS = ("run.completed", "run.failed", "run.cancelled")
TASK_OPEN, TASK_STARTED = "todo", "in_progress"
# Older ones are dropped: a client that far behind reloads everything anyway.
PROJECT_EVENTS_KEPT = 5000

MEMORY_ITEM_COLUMNS = (
    "id, workspace, kind, title, body, paths, source, confidence, status, created_at, updated_at,"
    " shared, author"
)

# The few places where the two databases need different SQL.
_AVG_DURATION = {
    False: "AVG((julianday(updated_at) - julianday(created_at)) * 86400)",
    True: "AVG(EXTRACT(EPOCH FROM (updated_at::timestamptz - created_at::timestamptz)))",
}
# Messages with the same timestamp keep the order they were added in.
_MESSAGE_ORDER = {False: "created_at, rowid", True: "created_at, id"}


class SqlStorage:
    """All persistence, over any `Database`."""

    def __init__(self, db: Database, secrets: SecretBox) -> None:
        self._db = db
        self._secrets = secrets
        self._postgres = db.dialect == POSTGRESQL

    def close(self) -> None:
        self._db.close()

    # -- low-level helpers -------------------------------------------------

    async def _run(self, sql: str, params: tuple[Any, ...] = ()) -> list[Row]:
        return await asyncio.to_thread(self._db.query, sql, params)

    async def _upsert(
        self,
        table: str,
        values: dict[str, Any],
        key: tuple[str, ...],
        keep: tuple[str, ...] = (),
    ) -> None:
        await self._run(*upsert(table, values, key, keep))

    async def _transact(self, work: Callable[[Transaction], T]) -> T:
        """Run `work` on a transaction, in a worker thread."""

        def run() -> T:
            with self._db.transaction() as tx:
                return work(tx)

        return await asyncio.to_thread(run)

    # -- users and sessions ------------------------------------------------

    async def save_user(self, user: UserRecord) -> None:
        await self._upsert(
            "users",
            {
                "id": user.id,
                "name": user.name,
                "password_hash": user.password_hash,
                "is_admin": int(user.is_admin),
                "disabled": int(user.disabled),
                "created_at": user.created_at.isoformat(),
            },
            ("id",),
        )

    async def get_user(self, user_id: str) -> UserRecord | None:
        rows = await self._run("SELECT * FROM users WHERE id=?", (user_id,))
        return UserRecord(**rows[0]) if rows else None

    async def get_user_by_name(self, name: str) -> UserRecord | None:
        rows = await self._run("SELECT * FROM users WHERE lower(name)=lower(?)", (name,))
        return UserRecord(**rows[0]) if rows else None

    async def list_users(self) -> list[UserRecord]:
        rows = await self._run("SELECT * FROM users ORDER BY name")
        return [UserRecord(**row) for row in rows]

    async def add_session(self, session: SessionRecord) -> None:
        await self._run(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at)"
            " VALUES (?, ?, ?, ?)",
            (
                session.token_hash,
                session.user_id,
                session.created_at.isoformat(),
                session.expires_at.isoformat(),
            ),
        )

    async def get_session(self, token_hash: str) -> SessionRecord | None:
        rows = await self._run("SELECT * FROM sessions WHERE token_hash=?", (token_hash,))
        return SessionRecord(**rows[0]) if rows else None

    async def delete_session(self, token_hash: str) -> None:
        await self._run("DELETE FROM sessions WHERE token_hash=?", (token_hash,))

    async def delete_user_sessions(self, user_id: str) -> None:
        await self._run("DELETE FROM sessions WHERE user_id=?", (user_id,))

    async def delete_expired_sessions(self, now: datetime) -> None:
        # Every timestamp is UTC ISO text, so text order is time order.
        await self._run("DELETE FROM sessions WHERE expires_at<=?", (now.isoformat(),))

    # -- specifications ----------------------------------------------------

    async def save_spec(self, spec: SpecRecord) -> None:
        values = spec.model_dump(mode="json")
        values["rounds"] = json.dumps(values["rounds"])
        values["feedback"] = json.dumps(values["feedback"])
        if values["draft"] is not None:
            values["draft"] = json.dumps(values["draft"])
        values["created_at"] = spec.created_at.isoformat()
        values["updated_at"] = spec.updated_at.isoformat()
        if spec.approved_at is not None:
            values["approved_at"] = spec.approved_at.isoformat()
        await self._upsert("specs", values, ("id",), keep=("project_id", "created_by"))
        data = {"status": spec.status}
        await self._announce("spec.changed", spec.id, spec.project_id, data)

    async def get_spec(self, spec_id: str) -> SpecRecord | None:
        mine, args = _mine()
        rows = await self._run("SELECT * FROM specs WHERE id=?" + mine, (spec_id, *args))
        return _spec_record(rows[0]) if rows else None

    async def list_specs(self, limit: int = 100) -> list[SpecRecord]:
        mine, args = _mine()
        rows = await self._run(
            f"SELECT * FROM specs WHERE 1=1{mine} ORDER BY created_at DESC LIMIT ?",
            (*args, limit),
        )
        return [_spec_record(row) for row in rows]

    # -- CI watches --------------------------------------------------------

    async def save_ci_watch(self, watch: CiWatch) -> None:
        values = watch.model_dump(mode="json")
        values["checks"] = json.dumps(values["checks"])
        for name in ("since", "next_check_at", "created_at", "updated_at"):
            values[name] = getattr(watch, name).isoformat()
        await self._upsert("ci_watches", values, ("id",), keep=("project_id", "created_at"))
        await self._announce("task.changed", watch.task_id, watch.project_id)

    async def get_ci_watch(self, watch_id: str) -> CiWatch | None:
        mine, args = _mine()
        rows = await self._run("SELECT * FROM ci_watches WHERE id=?" + mine, (watch_id, *args))
        return _ci_watch(rows[0]) if rows else None

    async def list_ci_watches(self, *, active: bool = False) -> list[CiWatch]:
        mine, args = _mine()
        only = " AND status IN ('watching', 'fixing')" if active else ""
        rows = await self._run(
            f"SELECT * FROM ci_watches WHERE 1=1{only}{mine} ORDER BY created_at, id", args
        )
        return [_ci_watch(row) for row in rows]

    async def claim_ci_watch(self, watch_id: str, head_sha: str) -> bool:
        """Take a watched commit to fix it, counting the attempt. Only one caller wins."""
        mine, args = _mine()

        def work(tx: Transaction) -> int:
            return tx.execute(
                "UPDATE ci_watches SET status='fixing', attempts=attempts+1, fix_run_id=NULL"
                " WHERE id=? AND head_sha=? AND status='watching'" + mine,
                (watch_id, head_sha, *args),
            ).rowcount

        return await self._transact(work) == 1

    # -- deployments -------------------------------------------------------

    async def add_deployment(self, deployment: Deployment) -> bool:
        """Record it once: False when this id is already there."""
        values = _deployment_values(deployment)
        sql, params = _insert("deployments", values)

        def work(tx: Transaction) -> bool:
            found = tx.execute("SELECT id FROM deployments WHERE id=?", (deployment.id,)).rows
            if found:
                return False
            tx.execute(sql, params)
            return True

        return await self._transact(work)

    async def save_deployment(self, deployment: Deployment) -> None:
        values = _deployment_values(deployment)
        await self._upsert("deployments", values, ("id",), keep=("project_id", "created_at"))

    async def get_deployment(self, deployment_id: str) -> Deployment | None:
        mine, args = _mine()
        rows = await self._run(
            "SELECT * FROM deployments WHERE id=?" + mine, (deployment_id, *args)
        )
        return _deployment(rows[0]) if rows else None

    async def list_deployments(self, project_id: str, limit: int = 100) -> list[Deployment]:
        """Newest first."""
        rows = await self._run(
            "SELECT * FROM deployments WHERE project_id=? ORDER BY created_at DESC, id LIMIT ?",
            (project_id, limit),
        )
        return [_deployment(row) for row in rows]

    async def claim_deployment(self, deployment_id: str, approved_by: str) -> bool:
        """Move a pending deployment to running, unless the project already runs one."""

        def work(tx: Transaction) -> int:
            return tx.execute(
                "UPDATE deployments SET status='running', approved_by=?, updated_at=?"
                " WHERE id=? AND status='pending' AND NOT EXISTS (SELECT 1 FROM deployments"
                " AS other WHERE other.project_id=deployments.project_id"
                " AND other.status='running')",
                (approved_by, utcnow().isoformat(), deployment_id),
            ).rowcount

        return await self._transact(work) == 1

    async def fail_running_deployments(self, why: str) -> None:
        await self._run(
            "UPDATE deployments SET status='failed', output=?, updated_at=? WHERE status='running'",
            (why, utcnow().isoformat()),
        )

    # -- tasks -------------------------------------------------------------

    async def save_task(self, task: TaskRecord) -> None:
        values = task.model_dump(mode="json")
        values["depends_on"] = json.dumps(values["depends_on"])
        values["files"] = json.dumps(values["files"])
        values["created_at"] = task.created_at.isoformat()
        values["updated_at"] = task.updated_at.isoformat()
        if task.lease_until is not None:
            values["lease_until"] = task.lease_until.isoformat()
        # Claims change only through claim_task and release_task, which are atomic.
        keep = ("project_id", "created_by", "claimed_by", "lease_until")
        await self._upsert("tasks", values, ("id",), keep=keep)
        data = {"status": task.status}
        await self._announce("task.changed", task.id, task.project_id, data)

    async def get_task(self, task_id: str) -> TaskRecord | None:
        mine, args = _mine()
        rows = await self._run("SELECT * FROM tasks WHERE id=?" + mine, (task_id, *args))
        return _task_record(rows[0]) if rows else None

    async def list_tasks(self, limit: int = 500) -> list[TaskRecord]:
        mine, args = _mine()
        rows = await self._run(
            f"SELECT * FROM tasks WHERE 1=1{mine} ORDER BY created_at, id LIMIT ?",
            (*args, limit),
        )
        return [_task_record(row) for row in rows]

    async def claim_task(
        self, task_id: str, holder: str, until: datetime, *, start: bool = False
    ) -> bool:
        """Take a task that nobody else holds. Of any number racing, exactly one wins."""
        mine, args = _mine()
        status = TASK_STARTED if start else TASK_OPEN

        def work(tx: Transaction) -> int:
            now = utcnow().isoformat()
            return tx.execute(
                "UPDATE tasks SET claimed_by=?, lease_until=?, status=?, updated_at=?"
                " WHERE id=? AND status=?"
                " AND (claimed_by IS NULL OR claimed_by=? OR lease_until<?)" + mine,
                (holder, until.isoformat(), status, now, task_id, TASK_OPEN, holder, now, *args),
            ).rowcount

        won = await self._transact(work) == 1
        if won:
            await self._announce("task.changed", task_id, project_for_new_rows())
        return won

    async def renew_task(self, task_id: str, until: datetime) -> None:
        mine, args = _mine()
        await self._run(
            "UPDATE tasks SET lease_until=? WHERE id=? AND claimed_by IS NOT NULL" + mine,
            (until.isoformat(), task_id, *args),
        )

    async def release_task(self, task_id: str) -> None:
        mine, args = _mine()
        await self._run(
            "UPDATE tasks SET claimed_by=NULL, lease_until=NULL WHERE id=?" + mine,
            (task_id, *args),
        )
        await self._announce("task.changed", task_id, project_for_new_rows())

    async def delete_task(self, task_id: str) -> None:
        mine, args = _mine()
        await self._run("DELETE FROM tasks WHERE id=?" + mine, (task_id, *args))
        await self._announce("task.changed", task_id, project_for_new_rows())

    # -- project events ----------------------------------------------------

    async def _announce(
        self, kind: str, ref_id: str, project_id: str, data: dict[str, Any] | None = None
    ) -> None:
        """Tell the project something changed. Never fails the change itself."""
        actor = actor_name() or "system"

        def insert() -> None:
            attempt = 0
            while True:
                try:
                    with self._db.transaction() as tx:
                        seq = tx.execute(
                            "SELECT COALESCE(MAX(seq), 0) + 1 AS seq FROM project_events"
                            " WHERE project_id=?",
                            (project_id,),
                        ).rows[0]["seq"]
                        tx.execute(
                            "INSERT INTO project_events (project_id, seq, at, actor, kind,"
                            " ref_id, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (
                                project_id,
                                seq,
                                utcnow().isoformat(),
                                actor,
                                kind,
                                ref_id,
                                json.dumps(data or {}),
                            ),
                        )
                        tx.execute(
                            "DELETE FROM project_events WHERE project_id=? AND seq<=?",
                            (project_id, seq - PROJECT_EVENTS_KEPT),
                        )
                        return
                except self._db.integrity_error:
                    attempt += 1
                    if attempt >= EVENT_ATTEMPTS:
                        raise

        try:
            await asyncio.to_thread(insert)
        except Exception:  # live updates are a convenience; the change is already saved
            logger.exception("Could not record the %s event", kind)

    async def _announce_run(self, kind: str, ref_id: str, run_id: str, status: str) -> None:
        rows = await self._run("SELECT project_id FROM runs WHERE id=?", (run_id,))
        if rows:
            data = {"run_id": run_id, "status": status}
            await self._announce(kind, ref_id, rows[0]["project_id"], data)

    async def list_project_events(
        self, project_id: str, after_seq: int, limit: int = 500
    ) -> list[ProjectEvent]:
        rows = await self._run(
            "SELECT * FROM project_events WHERE project_id=? AND seq>? ORDER BY seq LIMIT ?",
            (project_id, after_seq, limit),
        )
        return [ProjectEvent(**{**dict(row), "data": json.loads(row["data"])}) for row in rows]

    async def last_project_seq(self, project_id: str) -> int:
        rows = await self._run(
            "SELECT COALESCE(MAX(seq), 0) AS seq FROM project_events WHERE project_id=?",
            (project_id,),
        )
        return rows[0]["seq"]

    # -- secrets -----------------------------------------------------------

    async def encrypt_secrets(self) -> int:
        """Encrypt secrets saved before encryption. Safe to run at every start."""
        return await asyncio.to_thread(self._encrypt_secrets)

    def _encrypt_secrets(self) -> int:
        changed = 0
        with self._db.transaction() as tx:
            for row in tx.execute("SELECT id, api_key FROM providers").rows:
                key = row["api_key"]
                if key is not None and not is_sealed(key):
                    sealed = self._secrets.seal(key, f"providers:{row['id']}")
                    tx.execute("UPDATE providers SET api_key=? WHERE id=?", (sealed, row["id"]))
                    changed += 1
            for row in tx.execute("SELECT key, value FROM app_settings").rows:
                value = json.loads(row["value"])
                if not _is_secret_setting(row["key"]) or value is None or "sealed" in value:
                    continue
                context = f"app_settings:{row['key']}"
                sealed = json.dumps({"sealed": self._secrets.seal(row["value"], context)})
                tx.execute("UPDATE app_settings SET value=? WHERE key=?", (sealed, row["key"]))
                changed += 1
            for row in tx.execute("SELECT id, env FROM mcp_servers").rows:
                env = json.loads(row["env"])
                if all(is_sealed(value) for value in env.values()):
                    continue
                sealed_env = {
                    name: value
                    if is_sealed(value)
                    else self._secrets.seal(value, f"mcp_servers:{row['id']}:{name}")
                    for name, value in env.items()
                }
                tx.execute(
                    "UPDATE mcp_servers SET env=? WHERE id=?", (json.dumps(sealed_env), row["id"])
                )
                changed += 1
        if changed:
            self._after_encryption()
        return changed

    def _after_encryption(self) -> None:
        """PostgreSQL reclaims old row versions itself."""

    # -- erase ---------------------------------------------------------------

    async def erase_counts(self, project_id: str | None) -> tuple[dict[str, int], int]:
        def work(tx: Transaction) -> tuple[dict[str, int], int]:
            return _erase_rows(tx, project_id, dry_run=True), _running(tx, project_id)

        return await self._transact(work)

    async def erase_data(
        self, project_id: str | None, *, fresh: ProjectRecord, audit: AuditEntry
    ) -> dict[str, int]:
        def work(tx: Transaction) -> dict[str, int]:
            if self._postgres:
                # No task may start between the check and the delete.
                tx.execute("LOCK TABLE runs IN EXCLUSIVE MODE")
            else:
                tx.execute("PRAGMA secure_delete = ON")  # overwrite what is deleted
            if _running(tx, project_id):
                raise ConflictError(
                    "erase_busy", "Wait for running tasks to finish, or cancel them."
                )
            counts = _erase_rows(tx, project_id, dry_run=False)
            tx.execute(*upsert("projects", _project_values(fresh), ("id",), ("created_at",)))
            tx.execute(*_insert("audit_log", _audit_values(audit)))
            return counts

        return await self._transact(work)

    # -- import and retention ------------------------------------------------

    async def import_data(self, bundle: ImportBundle) -> None:
        project = project_for_new_rows()
        owner = {"project_id": project, "created_by": actor_name()}
        rows: list[tuple[str, dict[str, Any]]] = []
        rows += [("skills", _skill_values(skill)) for skill in bundle.skills]
        rows += [("agents", _agent_values(agent)) for agent in bundle.agents]
        rows += [
            ("workflows", {**_workflow_values(flow), "project_id": project})
            for flow in bundle.workflows
        ]
        rows += [("chats", {**_chat_values(chat), **owner}) for chat in bundle.chats]
        rows += [("chat_messages", _message_values(message)) for message in bundle.messages]
        rows += [("runs", _run_values(run.model_copy(update=owner))) for run in bundle.runs]
        rows += [("events", _event_values(event)) for event in bundle.events]

        def work(tx: Transaction) -> None:
            # Plain inserts: a clash with an existing row fails the whole import.
            for table, values in rows:
                tx.execute(*_insert(table, values))
            for key, value in bundle.settings.items():
                stored = {"key": key, "value": json.dumps(value)}
                tx.execute(*upsert("app_settings", stored, ("key",)))

        await self._transact(work)
        if bundle.workflows:
            await self._announce("workflow.changed", bundle.workflows[0].id, project)
        if bundle.chats:
            await self._announce("chat.changed", bundle.chats[0].id, project)

    async def prune_history(
        self,
        project_id: str,
        *,
        events_before: datetime | None = None,
        runs_before: datetime | None = None,
        chats_before: datetime | None = None,
        dry_run: bool = False,
    ) -> PruneCounts:
        def work(tx: Transaction) -> PruneCounts:
            counts = PruneCounts()
            if events_before or runs_before:
                _prune_runs(tx, project_id, events_before, runs_before, dry_run, counts)
            if chats_before:
                _prune_chats(tx, project_id, chats_before, dry_run, counts)
            return counts

        return await self._transact(work)

    # -- projects, members and audit ---------------------------------------

    async def save_project(self, project: ProjectRecord) -> None:
        values = _project_values(project)
        await self._upsert("projects", values, ("id",), keep=("created_at",))

    async def get_project(self, project_id: str) -> ProjectRecord | None:
        rows = await self._run("SELECT * FROM projects WHERE id=?", (project_id,))
        return _project_record(rows[0]) if rows else None

    async def list_projects(self) -> list[ProjectRecord]:
        rows = await self._run("SELECT * FROM projects ORDER BY created_at, name")
        return [_project_record(row) for row in rows]

    async def set_member(self, project_id: str, user_id: str, role: str) -> None:
        await self._upsert(
            "project_members",
            {"project_id": project_id, "user_id": user_id, "role": role},
            ("project_id", "user_id"),
        )

    async def remove_member(self, project_id: str, user_id: str) -> None:
        await self._run(
            "DELETE FROM project_members WHERE project_id=? AND user_id=?", (project_id, user_id)
        )

    async def list_members(self, project_id: str) -> list[MemberRecord]:
        rows = await self._run(
            "SELECT m.project_id, m.user_id, u.name, m.role FROM project_members m"
            " JOIN users u ON u.id = m.user_id WHERE m.project_id=? ORDER BY u.name",
            (project_id,),
        )
        return [MemberRecord(**dict(row)) for row in rows]

    async def memberships(self, user_id: str) -> dict[str, str]:
        """Project id -> the user's role in it."""
        rows = await self._run(
            "SELECT project_id, role FROM project_members WHERE user_id=?", (user_id,)
        )
        return {row["project_id"]: row["role"] for row in rows}

    async def add_audit(self, entry: AuditEntry) -> None:
        # Append only: nothing updates or deletes an entry.
        await self._run(*_insert("audit_log", _audit_values(entry)))

    async def list_audit(
        self, project_id: str | None, limit: int, *, actions_only: bool = False
    ) -> list[AuditEntry]:
        clauses, args = [], []
        if project_id is not None:
            clauses.append("project_id=?")
            args.append(project_id)
        if actions_only:
            clauses.append("action<>''")
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = await self._run(
            f"SELECT * FROM audit_log{where} ORDER BY id DESC LIMIT ?", (*args, limit)
        )
        return [AuditEntry(**dict(row)) for row in rows]

    # -- providers ---------------------------------------------------------

    def _sealed_key(self, provider: ProviderRecord) -> str | None:
        if provider.api_key is None:
            return None
        return self._secrets.seal(provider.api_key, f"providers:{provider.id}")

    def _provider(self, row: Row) -> ProviderRecord:
        record = _provider_record(row)
        if record.api_key is None:
            return record
        plain = self._secrets.open(record.api_key, f"providers:{record.id}")
        return record.model_copy(update={"api_key": plain})

    async def add_provider(self, provider: ProviderRecord) -> ProviderRecord:
        user = session_user()
        if user is not None:
            provider = provider.model_copy(update={"owner_id": user.user_id})
        await self._run(
            "INSERT INTO providers (owner_id, shared_projects,"
            " id, name, kind, base_url, model, api_key, created_at,"
            " capabilities, limits, fallback_provider_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                provider.owner_id,
                json.dumps(provider.shared_projects),
                provider.id,
                provider.name,
                provider.kind.value,
                provider.base_url,
                provider.model,
                self._sealed_key(provider),
                provider.created_at.isoformat(),
                provider.capabilities.model_dump_json(exclude_none=True),
                provider.limits.model_dump_json(exclude_none=True),
                provider.fallback_provider_id,
            ),
        )
        return provider

    async def update_provider(self, provider: ProviderRecord) -> ProviderRecord:
        await self._run(
            "UPDATE providers SET name=?, kind=?, base_url=?, model=?, api_key=?, capabilities=?,"
            " limits=?, fallback_provider_id=? WHERE id=?",
            (
                provider.name,
                provider.kind.value,
                provider.base_url,
                provider.model,
                self._sealed_key(provider),
                provider.capabilities.model_dump_json(exclude_none=True),
                provider.limits.model_dump_json(exclude_none=True),
                provider.fallback_provider_id,
                provider.id,
            ),
        )
        return provider

    async def add_routing_records(self, records: list[RoutingRecord]) -> None:
        key = ("run_id", "tier", "provider_id", "worker")
        for record in records:
            values = record.model_dump(mode="json")
            for flag in ("worker", "passed", "checked", "run_completed"):
                values[flag] = int(values[flag])
            await self._upsert("routing_records", values, key, keep=("project_id",))

    async def list_routing_records(self, limit: int = 5000) -> list[RoutingRecord]:
        """The project's newest records first."""
        mine, args = _mine()
        rows = await self._run(
            f"SELECT * FROM routing_records WHERE 1=1{mine}"
            " ORDER BY created_at DESC, run_id LIMIT ?",
            (*args, limit),
        )
        return [RoutingRecord.model_validate(dict(row)) for row in rows]

    async def add_provider_usage(
        self, provider_id: str, day: str, input_tokens: int, output_tokens: int, cost: float
    ) -> None:
        """Count one model call against the provider's usage for `day` (UTC, YYYY-MM-DD)."""
        await self._run(
            "INSERT INTO provider_usage (provider_id, day, requests, input_tokens,"
            " output_tokens, cost) VALUES (?, ?, 1, ?, ?, ?)"
            " ON CONFLICT (provider_id, day) DO UPDATE SET"
            " requests = provider_usage.requests + 1,"
            " input_tokens = provider_usage.input_tokens + excluded.input_tokens,"
            " output_tokens = provider_usage.output_tokens + excluded.output_tokens,"
            " cost = provider_usage.cost + excluded.cost",
            (provider_id, day, input_tokens, output_tokens, cost),
        )

    async def provider_usage(self, day: str) -> dict[str, ProviderUsage]:
        """Usage per provider id on `day`."""
        rows = await self._run("SELECT * FROM provider_usage WHERE day=?", (day,))
        return {
            row["provider_id"]: ProviderUsage(
                requests=row["requests"],
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
                cost=row["cost"],
            )
            for row in rows
        }

    async def get_provider(self, provider_id: str) -> ProviderRecord | None:
        rows = await self._run("SELECT * FROM providers WHERE id=?", (provider_id,))
        return self._provider(rows[0]) if rows and _usable(rows[0]) else None

    async def list_providers(self) -> list[ProviderRecord]:
        rows = await self._run("SELECT * FROM providers ORDER BY created_at")
        return [self._provider(row) for row in rows if _usable(row)]

    async def set_provider_sharing(self, provider_id: str, project_ids: list[str]) -> None:
        await self._run(
            "UPDATE providers SET shared_projects=? WHERE id=?",
            (json.dumps(project_ids), provider_id),
        )

    async def delete_provider(self, provider_id: str) -> None:
        await self._run("DELETE FROM providers WHERE id=?", (provider_id,))
        # Providers that fell back to this one now have no fallback.
        await self._run(
            "UPDATE providers SET fallback_provider_id=NULL WHERE fallback_provider_id=?",
            (provider_id,),
        )

    # -- runs --------------------------------------------------------------

    async def add_run(self, run: RunRecord) -> RunRecord:
        run = run.model_copy(
            update={"project_id": project_for_new_rows(), "created_by": actor_name()}
        )
        await self._run(*_insert("runs", _run_values(run)))
        data = {"run_id": run.id, "status": run.status.value}
        await self._announce("run.created", run.id, run.project_id, data)
        return run

    async def update_run_status(
        self,
        run_id: str,
        status: RunStatus,
        *,
        result: str | None = None,
        error: str | None = None,
    ) -> None:
        await self._run(
            "UPDATE runs SET status=?, result=COALESCE(?, result), error=COALESCE(?, error),"
            " updated_at=? WHERE id=?",
            (status.value, result, error, utcnow().isoformat(), run_id),
        )
        await self._announce_run("run.changed", run_id, run_id, status.value)

    async def update_run_usage(self, run_id: str, input_tokens: int, output_tokens: int) -> None:
        await self._run(
            "UPDATE runs SET input_tokens=?, output_tokens=? WHERE id=?",
            (input_tokens, output_tokens, run_id),
        )

    async def get_run(self, run_id: str) -> RunRecord | None:
        mine, args = _mine()
        rows = await self._run("SELECT * FROM runs WHERE id=?" + mine, (run_id, *args))
        return _run_record(rows[0]) if rows else None

    async def list_runs(self, limit: int = RUN_LIST_LIMIT) -> list[RunRecord]:
        mine, args = _mine()
        rows = await self._run(
            f"SELECT * FROM runs WHERE 1=1{mine} ORDER BY created_at DESC LIMIT ?", (*args, limit)
        )
        return [_run_record(row) for row in rows]

    async def list_paused_runs(self) -> list[RunRecord]:
        """Paused runs of every project, for the automatic continuation."""
        sql = "SELECT * FROM runs WHERE paused IS NOT NULL ORDER BY updated_at"
        rows = await self._run(sql)
        return [_run_record(row) for row in rows]

    async def fail_interrupted_runs(self) -> list[str]:
        """Mark runs and approvals left active by a previous process as finished.

        Returns the ids of the interrupted runs, so their event streams can be closed.
        """
        now = utcnow().isoformat()
        rows = await self._run("SELECT id FROM runs WHERE status IN (?, ?)", ACTIVE_STATUSES)
        await self._run(
            "UPDATE runs SET status=?, error=?, error_code=?, updated_at=? WHERE status IN (?, ?)",
            (RunStatus.FAILED.value, INTERRUPTED, "interrupted", now, *ACTIVE_STATUSES),
        )
        await self._run(
            "UPDATE approvals SET status=?, decided_at=? WHERE status=?",
            (ApprovalStatus.EXPIRED.value, now, ApprovalStatus.PENDING.value),
        )
        return [row["id"] for row in rows]

    async def reopen_run(
        self, run_id: str, agents: list[RunAgent], permissions: Permissions
    ) -> bool:
        """Set a stopped run running again. False if it is not stopped (any more)."""
        result = await asyncio.to_thread(
            self._db.execute,
            "UPDATE runs SET status=?, error=NULL, error_code=NULL, paused=NULL,"
            " agents=?, permissions=?, updated_at=? WHERE id=? AND status IN (?, ?)",
            (
                RunStatus.RUNNING.value,
                json.dumps([agent.model_dump() for agent in agents]),
                permissions.model_dump_json(),
                utcnow().isoformat(),
                run_id,
                RunStatus.FAILED.value,
                RunStatus.CANCELLED.value,
            ),
        )
        return result.rowcount == 1

    # -- checkpoints ---------------------------------------------------------

    async def save_checkpoint_setup(self, run_id: str, setup: dict[str, Any]) -> None:
        await self._upsert(
            "run_checkpoints",
            {
                "run_id": run_id,
                "setup": json.dumps(setup),
                "state": "{}",
                "updated_at": utcnow().isoformat(),
            },
            ("run_id",),
        )

    async def save_checkpoint_state(self, run_id: str, state: dict[str, Any]) -> None:
        await self._run(
            "UPDATE run_checkpoints SET state=?, updated_at=? WHERE run_id=?",
            (json.dumps(state), utcnow().isoformat(), run_id),
        )

    async def get_checkpoint(self, run_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """(setup, state) of a run's checkpoint, if it has one."""
        rows = await self._run("SELECT setup, state FROM run_checkpoints WHERE run_id=?", (run_id,))
        return (json.loads(rows[0]["setup"]), json.loads(rows[0]["state"])) if rows else None

    async def drop_checkpoint(self, run_id: str) -> None:
        await self._run("DELETE FROM run_checkpoints WHERE run_id=?", (run_id,))
        await self._run("DELETE FROM run_turns WHERE run_id=?", (run_id,))

    async def save_turn(self, run_id: str, node: str, data: dict[str, Any]) -> None:
        await self._upsert(
            "run_turns",
            {
                "run_id": run_id,
                "node": node,
                "data": json.dumps(data),
                "updated_at": utcnow().isoformat(),
            },
            ("run_id", "node"),
        )

    async def get_turn(self, run_id: str, node: str) -> dict[str, Any] | None:
        rows = await self._run(
            "SELECT data FROM run_turns WHERE run_id=? AND node=?", (run_id, node)
        )
        return json.loads(rows[0]["data"]) if rows else None

    async def drop_turn(self, run_id: str, node: str) -> None:
        await self._run("DELETE FROM run_turns WHERE run_id=? AND node=?", (run_id, node))

    async def checkpointed_run_ids(self) -> set[str]:
        rows = await self._run("SELECT run_id FROM run_checkpoints")
        return {row["run_id"] for row in rows}

    # -- events ------------------------------------------------------------

    async def add_event(
        self,
        run_id: str,
        event_type: str,
        data: dict[str, Any],
        *,
        closes: RunStatus | None = None,
    ) -> RunEvent:
        """Save an event. A closing event sets the run's status in the same step, so whoever
        sees the run finished also finds how it ended."""

        def insert() -> RunEvent:
            attempt = 0
            while True:
                try:
                    with self._db.transaction() as tx:
                        seq = tx.execute(
                            "SELECT COALESCE(MAX(seq), 0) + 1 AS seq FROM events WHERE run_id=?",
                            (run_id,),
                        ).rows[0]["seq"]
                        event = RunEvent(
                            run_id=run_id, seq=seq, type=event_type, data=data, created_at=utcnow()
                        )
                        created = event.created_at.isoformat()
                        tx.execute(
                            "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
                            (run_id, seq, event_type, json.dumps(data), created),
                        )
                        if closes is not None:
                            tx.execute(
                                "UPDATE runs SET status=?, result=COALESCE(?, result),"
                                " error=COALESCE(?, error), error_code=COALESCE(?, error_code),"
                                " paused=?, updated_at=? WHERE id=?",
                                (
                                    closes.value,
                                    data.get("result"),
                                    data.get("error"),
                                    data.get("error_code"),
                                    json.dumps(data["paused"]) if data.get("paused") else None,
                                    created,
                                    run_id,
                                ),
                            )
                        return event
                except self._db.integrity_error:
                    attempt += 1
                    if attempt >= EVENT_ATTEMPTS:
                        raise

        event = await asyncio.to_thread(insert)
        if closes is not None:
            await self._announce_run("run.changed", run_id, run_id, closes.value)
        return event

    async def list_events(self, run_id: str, after_seq: int = 0) -> list[RunEvent]:
        rows = await self._run(
            "SELECT * FROM events WHERE run_id=? AND seq>? ORDER BY seq", (run_id, after_seq)
        )
        return [
            RunEvent(
                run_id=row["run_id"],
                seq=row["seq"],
                type=row["type"],
                data=json.loads(row["data"]),
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    # -- approvals ---------------------------------------------------------

    async def add_approval(self, approval: ApprovalRecord) -> ApprovalRecord:
        """Save the question and mark its task as waiting, in one step for every reader."""

        def work(tx: Transaction) -> None:
            tx.execute(
                "INSERT INTO approvals (id, run_id, tool, arguments, status, created_at,"
                " decided_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    approval.id,
                    approval.run_id,
                    approval.tool,
                    json.dumps(approval.arguments),
                    approval.status.value,
                    approval.created_at.isoformat(),
                    None,
                ),
            )
            tx.execute(
                "UPDATE runs SET status=?, updated_at=? WHERE id=? AND status=?",
                (
                    RunStatus.AWAITING_APPROVAL.value,
                    utcnow().isoformat(),
                    approval.run_id,
                    RunStatus.RUNNING.value,
                ),
            )

        await self._transact(work)
        await self._announce_run(
            "approval.requested", approval.id, approval.run_id, approval.status.value
        )
        return approval

    async def decide_approval(self, approval_id: str, status: ApprovalStatus) -> None:
        await self._run(
            "UPDATE approvals SET status=?, decided_at=?, decided_by=? WHERE id=?",
            (status.value, utcnow().isoformat(), actor_name(), approval_id),
        )
        rows = await self._run("SELECT run_id FROM approvals WHERE id=?", (approval_id,))
        if rows:
            await self._announce_run(
                "approval.decided", approval_id, rows[0]["run_id"], status.value
            )

    async def get_approval(self, approval_id: str) -> ApprovalRecord | None:
        mine, args = _mine_through_run()
        rows = await self._run("SELECT * FROM approvals WHERE id=?" + mine, (approval_id, *args))
        return _approval(rows[0]) if rows else None

    async def run_statistics(self, *, since: str, failures: int) -> dict[str, Any]:
        """Aggregates for the monitoring page (one round trip per query, all bounded)."""

        mine, args = _mine()
        joined, _ = _mine("r.project_id")
        waiting, _ = _mine_through_run()

        def query() -> dict[str, Any]:
            with self._db.transaction() as tx:
                by_status = {
                    row["status"]: row["n"]
                    for row in tx.execute(
                        f"SELECT status, COUNT(*) AS n FROM runs WHERE 1=1{mine} GROUP BY status",
                        args,
                    ).rows
                }
                by_mode = {
                    row["mode"]: row["n"]
                    for row in tx.execute(
                        f"SELECT mode, COUNT(*) AS n FROM runs WHERE 1=1{mine} GROUP BY mode", args
                    ).rows
                }
                tokens = tx.execute(
                    "SELECT COALESCE(SUM(input_tokens), 0) AS tokens_in,"
                    f" COALESCE(SUM(output_tokens), 0) AS tokens_out FROM runs WHERE 1=1{mine}",
                    args,
                ).rows[0]
                by_provider = tx.execute(
                    "SELECT p.id AS id, COALESCE(p.name, '(deleted provider)') AS name,"
                    " COALESCE(p.model, '') AS model, COUNT(*) AS runs,"
                    " SUM(r.input_tokens) AS input_tokens, SUM(r.output_tokens) AS output_tokens"
                    " FROM runs r LEFT JOIN providers p ON p.id = r.provider_id"
                    f" WHERE 1=1{joined}"
                    " GROUP BY r.provider_id, p.id, p.name, p.model"
                    " ORDER BY SUM(r.input_tokens + r.output_tokens) DESC, r.provider_id",
                    args,
                ).rows
                duration = tx.execute(
                    f"SELECT {_AVG_DURATION[self._postgres]} AS seconds"
                    f" FROM runs WHERE status = 'completed'{mine}",
                    args,
                ).rows[0]["seconds"]
                activity = tx.execute(
                    "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS runs,"
                    " SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed,"
                    " SUM(input_tokens + output_tokens) AS tokens"
                    f" FROM runs WHERE substr(created_at, 1, 10) >= ?{mine}"
                    " GROUP BY day ORDER BY day",
                    (since, *args),
                ).rows
                failed = tx.execute(
                    "SELECT id, task, error, updated_at FROM runs WHERE status = 'failed'"
                    f"{mine} ORDER BY updated_at DESC LIMIT ?",
                    (*args, failures),
                ).rows
                pending = tx.execute(
                    f"SELECT COUNT(*) AS n FROM approvals WHERE status = 'pending'{waiting}", args
                ).rows[0]["n"]
            return {
                "runs_by_status": by_status,
                "runs_by_mode": by_mode,
                "total_runs": sum(by_status.values()),
                "tokens": {"input": int(tokens["tokens_in"]), "output": int(tokens["tokens_out"])},
                "by_provider": [
                    {
                        "provider_id": row["id"],
                        "name": row["name"],
                        "model": row["model"],
                        "runs": row["runs"],
                        "input_tokens": int(row["input_tokens"] or 0),
                        "output_tokens": int(row["output_tokens"] or 0),
                    }
                    for row in by_provider
                ],
                "avg_duration_s": round(float(duration), 1) if duration is not None else None,
                "activity": [
                    {
                        "day": row["day"],
                        "runs": row["runs"],
                        "failed": int(row["failed"] or 0),
                        "tokens": int(row["tokens"] or 0),
                    }
                    for row in activity
                ],
                "recent_failures": [
                    {"id": r["id"], "task": r["task"], "error": r["error"], "at": r["updated_at"]}
                    for r in failed
                ],
                "pending_approvals": pending,
            }

        return await asyncio.to_thread(query)

    # -- agents and settings -----------------------------------------------

    async def save_agent(self, agent: AgentRecord) -> AgentRecord:
        await self._upsert("agents", _agent_values(agent), ("id",))
        return agent

    async def list_agents(self) -> list[AgentRecord]:
        rows = await self._run("SELECT * FROM agents ORDER BY created_at")
        return [_agent_record(row) for row in rows]

    async def get_agent(self, agent_id: str) -> AgentRecord | None:
        rows = await self._run("SELECT * FROM agents WHERE id=?", (agent_id,))
        return _agent_record(rows[0]) if rows else None

    async def delete_agent(self, agent_id: str) -> None:
        await self._run("DELETE FROM agents WHERE id=?", (agent_id,))

    async def get_setting(self, key: str) -> Any:
        rows = await self._run("SELECT value FROM app_settings WHERE key=?", (key,))
        value = json.loads(rows[0]["value"]) if rows else None
        if _is_secret_setting(key) and isinstance(value, dict) and "sealed" in value:
            return json.loads(self._secrets.open(value["sealed"], f"app_settings:{key}"))
        return value

    async def set_setting(self, key: str, value: Any) -> None:
        if _is_secret_setting(key) and value is not None:
            value = {"sealed": self._secrets.seal(json.dumps(value), f"app_settings:{key}")}
        await self._upsert("app_settings", {"key": key, "value": json.dumps(value)}, ("key",))

    # -- workflows and skills ------------------------------------------------

    async def save_workflow(self, workflow: WorkflowRecord) -> WorkflowRecord:
        await self._upsert(
            "workflows",
            {
                **_workflow_values(workflow),
                "project_id": project_for_new_rows(),
            },
            ("id",),
            keep=("project_id",),
        )
        await self._announce("workflow.changed", workflow.id, project_for_new_rows())
        return workflow

    async def list_workflows(self) -> list[WorkflowRecord]:
        mine, args = _mine()
        rows = await self._run(f"SELECT * FROM workflows WHERE 1=1{mine} ORDER BY created_at", args)
        return [_workflow_record(row) for row in rows]

    async def get_workflow(self, workflow_id: str) -> WorkflowRecord | None:
        mine, args = _mine()
        rows = await self._run("SELECT * FROM workflows WHERE id=?" + mine, (workflow_id, *args))
        return _workflow_record(rows[0]) if rows else None

    async def delete_workflow(self, workflow_id: str) -> None:
        mine, args = _mine()
        await self._run("DELETE FROM workflows WHERE id=?" + mine, (workflow_id, *args))
        await self._announce("workflow.changed", workflow_id, project_for_new_rows())

    async def save_skill(self, skill: SkillRecord) -> SkillRecord:
        await self._upsert("skills", _skill_values(skill), ("id",))
        return skill

    async def add_skill_version(self, skill: SkillRecord, keep: int) -> None:
        """Remember a skill as it was, keeping only the newest `keep` versions."""
        await self._run(
            "INSERT INTO skill_versions (skill_id, saved_at, data) VALUES (?, ?, ?)",
            (skill.id, utcnow().isoformat(), skill.model_dump_json()),
        )
        await self._run(
            "DELETE FROM skill_versions WHERE skill_id=? AND id NOT IN"
            " (SELECT id FROM skill_versions WHERE skill_id=? ORDER BY id DESC LIMIT ?)",
            (skill.id, skill.id, keep),
        )

    async def list_skill_versions(self, skill_id: str) -> list[tuple[int, str, SkillRecord]]:
        """(version id, saved at, the skill as it was), newest first."""
        rows = await self._run(
            "SELECT id, saved_at, data FROM skill_versions WHERE skill_id=? ORDER BY id DESC",
            (skill_id,),
        )
        return [
            (row["id"], row["saved_at"], SkillRecord.model_validate_json(row["data"]))
            for row in rows
        ]

    async def delete_skill_versions(self, skill_id: str) -> None:
        await self._run("DELETE FROM skill_versions WHERE skill_id=?", (skill_id,))

    async def save_skill_source(self, source: SkillSourceRecord) -> SkillSourceRecord:
        await self._upsert(
            "skill_sources",
            {
                "id": source.id,
                "name": source.name,
                "kind": source.kind,
                "location": source.location,
                "ref": source.ref,
                "path": source.path,
                "created_at": source.created_at.isoformat(),
            },
            ("id",),
        )
        return source

    async def list_skill_sources(self) -> list[SkillSourceRecord]:
        rows = await self._run("SELECT * FROM skill_sources ORDER BY created_at")
        return [SkillSourceRecord(**dict(row)) for row in rows]

    async def delete_skill_source(self, source_id: str) -> None:
        await self._run("DELETE FROM skill_sources WHERE id=?", (source_id,))

    async def list_skills(self) -> list[SkillRecord]:
        rows = await self._run("SELECT * FROM skills ORDER BY name")
        return [SkillRecord(**dict(row)) for row in rows]

    async def get_skills(self, skill_ids: list[str]) -> list[SkillRecord]:
        """Skills in the given order; unknown ids are skipped."""
        if not skill_ids:
            return []
        marks = ", ".join("?" for _ in skill_ids)
        rows = await self._run(f"SELECT * FROM skills WHERE id IN ({marks})", tuple(skill_ids))
        found = {row["id"]: SkillRecord(**dict(row)) for row in rows}
        return [found[i] for i in skill_ids if i in found]

    async def delete_skill(self, skill_id: str) -> None:
        await self._run("DELETE FROM skills WHERE id=?", (skill_id,))

    async def runs_by_workspace(self) -> dict[str, tuple[int, str | None]]:
        """Workspace path -> (number of runs, latest run time)."""
        mine, args = _mine()
        rows = await self._run(
            "SELECT workspace, COUNT(*) AS n, MAX(created_at) AS last FROM runs"
            f" WHERE 1=1{mine} GROUP BY workspace",
            args,
        )
        return {row["workspace"]: (row["n"], row["last"]) for row in rows}

    async def list_runs_in_workspace(self, path: str, limit: int = 20) -> list[RunRecord]:
        mine, args = _mine()
        rows = await self._run(
            f"SELECT * FROM runs WHERE workspace=?{mine} ORDER BY created_at DESC LIMIT ?",
            (path, *args, limit),
        )
        return [_run_record(row) for row in rows]

    # -- chats ---------------------------------------------------------------

    async def save_chat(self, chat: ChatRecord) -> ChatRecord:
        await self._upsert(
            "chats",
            {
                **_chat_values(chat),
                "project_id": project_for_new_rows(),
                "created_by": actor_name(),
            },
            ("id",),
            keep=("project_id", "created_by"),
        )
        await self._announce("chat.changed", chat.id, project_for_new_rows())
        return chat

    async def list_chats(self, limit: int = RUN_LIST_LIMIT) -> list[ChatRecord]:
        mine, args = _my_chats()
        rows = await self._run(
            f"SELECT * FROM chats WHERE 1=1{mine} ORDER BY updated_at DESC LIMIT ?", (*args, limit)
        )
        return [ChatRecord(**dict(row)) for row in rows]

    async def get_chat(self, chat_id: str) -> ChatRecord | None:
        mine, args = _my_chats()
        rows = await self._run("SELECT * FROM chats WHERE id=?" + mine, (chat_id, *args))
        return ChatRecord(**dict(rows[0])) if rows else None

    async def delete_chat(self, chat_id: str) -> None:
        if await self.get_chat(chat_id) is None:
            return
        await self._run("DELETE FROM chat_messages WHERE chat_id=?", (chat_id,))
        await self._run("DELETE FROM chats WHERE id=?", (chat_id,))
        await self._announce("chat.deleted", chat_id, project_for_new_rows())

    async def add_chat_message(self, message: ChatMessageRecord) -> ChatMessageRecord:
        await self._run(
            "INSERT INTO chat_messages VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                message.id,
                message.chat_id,
                message.role,
                message.content,
                message.created_at.isoformat(),
                message.input_tokens,
                message.output_tokens,
            ),
        )
        return message

    async def list_chat_messages(self, chat_id: str) -> list[ChatMessageRecord]:
        rows = await self._run(
            "SELECT * FROM chat_messages WHERE chat_id=?"
            f" ORDER BY {_MESSAGE_ORDER[self._postgres]}",
            (chat_id,),
        )
        return [ChatMessageRecord(**dict(row)) for row in rows]

    # -- MCP servers ---------------------------------------------------------

    async def save_mcp_server(self, server: McpServerRecord) -> McpServerRecord:
        await self._upsert(
            "mcp_servers",
            {
                "id": server.id,
                "name": server.name,
                "command": server.command,
                "args": json.dumps(server.args),
                "env": json.dumps(self._seal_env(server.id, server.env)),
                "enabled": int(server.enabled),
                "tools": json.dumps([tool.model_dump() for tool in server.tools]),
                "last_error": server.last_error,
                "created_at": server.created_at.isoformat(),
                "updated_at": server.updated_at.isoformat(),
                "record_outcomes": int(server.record_outcomes),
            },
            ("id",),
        )
        return server

    async def list_mcp_servers(self) -> list[McpServerRecord]:
        rows = await self._run("SELECT * FROM mcp_servers ORDER BY created_at")
        return [self._mcp(row) for row in rows]

    async def get_mcp_server(self, server_id: str) -> McpServerRecord | None:
        rows = await self._run("SELECT * FROM mcp_servers WHERE id=?", (server_id,))
        return self._mcp(rows[0]) if rows else None

    def _seal_env(self, server_id: str, env: dict[str, str]) -> dict[str, str]:
        return {
            name: self._secrets.seal(value, f"mcp_servers:{server_id}:{name}")
            for name, value in env.items()
        }

    def _mcp(self, row: Row) -> McpServerRecord:
        record = _mcp_record(row)
        env = {
            name: self._secrets.open(value, f"mcp_servers:{record.id}:{name}")
            for name, value in record.env.items()
        }
        return record.model_copy(update={"env": env})

    async def delete_mcp_server(self, server_id: str) -> None:
        await self._run("DELETE FROM mcp_servers WHERE id=?", (server_id,))

    # -- workspaces --------------------------------------------------------

    async def add_workspace(self, workspace: WorkspaceRecord) -> WorkspaceRecord:
        await self._run(
            "INSERT INTO workspaces (id, name, path, created_at, project_id)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                workspace.id,
                workspace.name,
                workspace.path,
                workspace.created_at.isoformat(),
                project_for_new_rows(),
            ),
        )
        await self._announce("workspace.changed", workspace.id, project_for_new_rows())
        return workspace

    async def list_workspaces(self) -> list[WorkspaceRecord]:
        mine, args = _mine()
        rows = await self._run(
            f"SELECT * FROM workspaces WHERE 1=1{mine}"
            " ORDER BY last_used_at IS NULL, last_used_at DESC, name",
            args,
        )
        return [WorkspaceRecord(**dict(row)) for row in rows]

    async def get_workspace(self, workspace_id: str) -> WorkspaceRecord | None:
        mine, args = _mine()
        rows = await self._run("SELECT * FROM workspaces WHERE id=?" + mine, (workspace_id, *args))
        return WorkspaceRecord(**dict(rows[0])) if rows else None

    async def find_workspace_by_path(self, path: str) -> WorkspaceRecord | None:
        rows = await self._run("SELECT * FROM workspaces WHERE path=?", (path,))
        return WorkspaceRecord(**dict(rows[0])) if rows else None

    async def workspace_folders(self) -> list[tuple[str, str]]:
        """(path, project id) of every workspace, whichever project asks."""
        rows = await self._run("SELECT path, project_id FROM workspaces")
        return [(row["path"], row["project_id"]) for row in rows]

    async def rename_workspace(self, workspace_id: str, name: str) -> None:
        mine, args = _mine()
        await self._run(
            "UPDATE workspaces SET name=? WHERE id=?" + mine, (name, workspace_id, *args)
        )

    async def touch_workspace(self, workspace_id: str) -> None:
        await self._run(
            "UPDATE workspaces SET last_used_at=? WHERE id=?",
            (utcnow().isoformat(), workspace_id),
        )

    async def delete_workspace(self, workspace_id: str) -> None:
        mine, args = _mine()
        await self._run("DELETE FROM workspaces WHERE id=?" + mine, (workspace_id, *args))
        await self._announce("workspace.changed", workspace_id, project_for_new_rows())

    async def list_approvals(self, status: ApprovalStatus | None = None) -> list[ApprovalRecord]:
        mine, args = _mine_through_run()
        if status is None:
            rows = await self._run(
                f"SELECT * FROM approvals WHERE 1=1{mine} ORDER BY created_at DESC", args
            )
        else:
            rows = await self._run(
                f"SELECT * FROM approvals WHERE status=?{mine} ORDER BY created_at",
                (status.value, *args),
            )
        return [_approval(row) for row in rows]

    # -- memory graph --------------------------------------------------------

    async def save_memory_item(
        self,
        item: MemoryItem,
        *,
        actor: str,
        action: str,
        before: MemoryItem | None = None,
        at: datetime,
    ) -> MemoryItem:
        project = project_for_new_rows()

        def work(tx: Transaction) -> None:
            values = {**_memory_item_values(item), "project_id": project}
            tx.execute(*upsert("memory_items", values, ("id",), keep=("project_id",)))
            _record_memory_change(tx, item.id, at, actor, action, before, item)

        await self._transact(work)
        await self._announce("memory.changed", item.id, project)
        return item

    async def get_memory_item(self, item_id: str) -> MemoryItem | None:
        mine, args = _mine()
        rows = await self._run(
            f"SELECT {MEMORY_ITEM_COLUMNS} FROM memory_items WHERE id=?{mine}", (item_id, *args)
        )
        return _memory_item(rows[0]) if rows else None

    async def list_memory_items(
        self, workspace: str, *, include_deleted: bool = False
    ) -> list[MemoryItem]:
        mine, args = _mine()
        team, team_args = _shared_with(workspace)
        where = f"(workspace=? OR ({team})){mine}"
        sql = f"SELECT {MEMORY_ITEM_COLUMNS} FROM memory_items WHERE {where}"
        if not include_deleted:
            sql += f" AND status != '{MemoryStatus.DELETED.value}'"
        rows = await self._run(sql + " ORDER BY updated_at DESC", (workspace, *team_args, *args))
        return [_memory_item(row) for row in rows]

    async def purge_memory_item(self, item_id: str, *, actor: str, at: datetime) -> None:
        def work(tx: Transaction) -> None:
            tx.execute("DELETE FROM memory_items WHERE id=?", (item_id,))
            tx.execute("DELETE FROM memory_history WHERE item_id=?", (item_id,))
            tx.execute("DELETE FROM memory_edges WHERE src=? OR dst=?", (item_id, item_id))
            _record_memory_change(tx, item_id, at, actor, "purged", None, None)

        await self._transact(work)

    async def memory_history(self, item_id: str) -> list[MemoryChange]:
        rows = await self._run(
            "SELECT id, item_id, at, actor, action, before, after FROM memory_history"
            " WHERE item_id=? ORDER BY id DESC",
            (item_id,),
        )
        return [
            MemoryChange(
                id=row["id"],
                item_id=row["item_id"],
                at=datetime.fromisoformat(row["at"]),
                actor=row["actor"],
                action=row["action"],
                before=json.loads(row["before"]) if row["before"] else None,
                after=json.loads(row["after"]) if row["after"] else None,
            )
            for row in rows
        ]

    async def add_memory_edge(self, edge: MemoryEdge) -> bool:
        result = await asyncio.to_thread(
            self._db.execute,
            "INSERT INTO memory_edges (id, workspace, src, dst, kind, source, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
            (
                edge.id,
                edge.workspace,
                edge.src,
                edge.dst,
                edge.kind.value,
                edge.source.model_dump_json(exclude_none=True),
                edge.created_at.isoformat(),
            ),
        )
        return result.rowcount > 0

    async def remove_memory_edge(self, edge_id: str) -> MemoryEdge | None:
        mine, args = _mine_through_item()

        def work(tx: Transaction) -> MemoryEdge | None:
            sql = "SELECT * FROM memory_edges WHERE id=?" + mine
            rows = tx.execute(sql, (edge_id, *args)).rows
            if not rows:
                return None
            tx.execute("DELETE FROM memory_edges WHERE id=?", (edge_id,))
            return _memory_edge(rows[0])

        return await self._transact(work)

    async def list_memory_edges(self, workspace: str) -> list[MemoryEdge]:
        mine, args = _mine_through_item()
        team, team_args = _shared_with(workspace)
        # Another folder's link is visible only when both of its ends are shared.
        visible = f"SELECT id FROM memory_items WHERE {team}"
        rows = await self._run(
            f"SELECT * FROM memory_edges WHERE (workspace=? OR (src IN ({visible})"
            f" AND dst IN ({visible}))){mine} ORDER BY created_at",
            (workspace, *team_args, *team_args, *args),
        )
        return [_memory_edge(row) for row in rows]

    async def memory_stamp(self) -> str:
        """Changes whenever memory does, also when another server wrote to the database."""
        rows = await self._run(
            "SELECT (SELECT COUNT(*) FROM memory_history) AS changes,"
            " (SELECT COALESCE(MAX(id), 0) FROM memory_history) AS last_change,"
            " (SELECT COUNT(*) FROM memory_edges) AS links,"
            " (SELECT COALESCE(MAX(created_at), '') FROM memory_edges) AS last_link",
            (),
        )
        return "|".join(str(value) for value in dict(rows[0]).values())


def _mine(column: str = "project_id") -> tuple[str, tuple[str, ...]]:
    """SQL limiting a statement to the request's project; nothing outside a request."""
    project = current_project()
    return ("", ()) if project is None else (f" AND {column}=?", (project,))


def _deployment_values(deployment: Deployment) -> dict[str, Any]:
    values = deployment.model_dump(mode="json")
    values["webhook"] = int(deployment.webhook)
    values["created_at"] = deployment.created_at.isoformat()
    values["updated_at"] = deployment.updated_at.isoformat()
    return values


def _deployment(row: Row) -> Deployment:
    return Deployment(**dict(row))


def _project_values(project: ProjectRecord) -> dict[str, Any]:
    return {
        "id": project.id,
        "name": project.name,
        "share_transcripts": int(project.share_transcripts),
        "product_owner_agent_id": project.product_owner_agent_id,
        "po_instructions": project.po_instructions,
        "po_model_tier": project.po_model_tier,
        "po_ask_level": project.po_ask_level,
        "tier_providers": json.dumps(project.tier_providers),
        "test_command": project.test_command,
        "lint_command": project.lint_command,
        "pr_granularity": project.pr_granularity,
        "ci_fix_attempts": project.ci_fix_attempts,
        "command_rules": json.dumps([r.model_dump() for r in project.command_rules]),
        "merge_policy": project.merge_policy,
        "protected_paths": json.dumps(project.protected_paths),
        "created_at": project.created_at.isoformat(),
    }


def _audit_values(entry: AuditEntry) -> dict[str, Any]:
    values = entry.model_dump(exclude={"id"})
    values["at"] = entry.at.isoformat()
    return values


def _running(tx: Transaction, project_id: str | None) -> int:
    sql = "SELECT COUNT(*) AS n FROM runs WHERE status IN (?, ?)"
    if project_id is None:
        return tx.execute(sql, ACTIVE_STATUSES).rows[0]["n"]
    return tx.execute(f"{sql} AND project_id=?", (*ACTIVE_STATUSES, project_id)).rows[0]["n"]


def _erase_rows(tx: Transaction, project_id: str | None, *, dry_run: bool) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table, where, params in erase_plan(project_id):
        clause = f" WHERE {where}" if where else ""
        found = tx.execute(f"SELECT COUNT(*) AS n FROM {table}{clause}", params)
        counts[table] = found.rows[0]["n"]
        if not dry_run:
            tx.execute(f"DELETE FROM {table}{clause}", params)
    return counts


def _insert(table: str, values: dict[str, Any]) -> tuple[str, tuple[Any, ...]]:
    marks = ", ".join("?" for _ in values)
    sql = f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})"
    return sql, tuple(values.values())


def _run_values(run: RunRecord) -> dict[str, Any]:
    return {
        "runner_id": run.runner_id,
        "project_id": run.project_id,
        "created_by": run.created_by,
        "id": run.id,
        "task": run.task,
        "provider_id": run.provider_id,
        "workspace": run.workspace,
        "status": run.status.value,
        "result": run.result,
        "error": run.error,
        "error_code": run.error_code,
        "paused": json.dumps(run.paused) if run.paused else None,
        "created_at": run.created_at.isoformat(),
        "updated_at": run.updated_at.isoformat(),
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "mode": run.mode.value,
        "agents": json.dumps([agent.model_dump() for agent in run.agents]),
        "parent_run_id": run.parent_run_id,
        "context_run_ids": json.dumps(run.context_run_ids),
        "workflow_id": run.workflow_id,
        "workflow_name": run.workflow_name,
        "skills": json.dumps(run.skills),
        "files": json.dumps(run.files),
        "permissions": run.permissions.model_dump_json(),
        "edges": json.dumps(run.edges),
    }


def _event_values(event: RunEvent) -> dict[str, Any]:
    return {
        "run_id": event.run_id,
        "seq": event.seq,
        "type": event.type,
        "data": json.dumps(event.data),
        "created_at": event.created_at.isoformat(),
    }


def _agent_values(agent: AgentRecord) -> dict[str, Any]:
    return {
        "id": agent.id,
        "name": agent.name,
        "role": agent.role.value,
        "provider_id": agent.provider_id,
        "instructions": agent.instructions,
        "tools": json.dumps(agent.tools),
        "max_steps": agent.max_steps,
        "created_at": agent.created_at.isoformat(),
        "description": agent.description,
        "skills": json.dumps(agent.skills),
        "requirements": agent.requirements.model_dump_json(),
        "params": agent.params.model_dump_json(exclude_defaults=True),
        "fallback_provider_ids": json.dumps(agent.fallback_provider_ids),
        "tier": agent.tier,
    }


def _skill_values(skill: SkillRecord) -> dict[str, Any]:
    return {
        "id": skill.id,
        "name": skill.name,
        "description": skill.description,
        "body": skill.body,
        "source": skill.source,
        "source_url": skill.source_url,
        "installed_at": skill.installed_at.isoformat(),
        "source_ref": skill.source_ref,
        "author": skill.author,
        "license": skill.license,
        "pinned": int(skill.pinned),
    }


def _workflow_values(workflow: WorkflowRecord) -> dict[str, Any]:
    return {
        "id": workflow.id,
        "name": workflow.name,
        "description": workflow.description,
        "nodes": json.dumps([node.model_dump() for node in workflow.nodes]),
        "edges": json.dumps([edge.model_dump() for edge in workflow.edges]),
        "delegation": int(workflow.delegation),
        "created_at": workflow.created_at.isoformat(),
        "updated_at": workflow.updated_at.isoformat(),
    }


def _chat_values(chat: ChatRecord) -> dict[str, Any]:
    return {
        "id": chat.id,
        "title": chat.title,
        "provider_id": chat.provider_id,
        "created_at": chat.created_at.isoformat(),
        "updated_at": chat.updated_at.isoformat(),
    }


def _message_values(message: ChatMessageRecord) -> dict[str, Any]:
    return {
        "id": message.id,
        "chat_id": message.chat_id,
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at.isoformat(),
        "input_tokens": message.input_tokens,
        "output_tokens": message.output_tokens,
    }


def _prune_runs(
    tx: Transaction,
    project_id: str,
    events_before: datetime | None,
    runs_before: datetime | None,
    dry_run: bool,
    counts: PruneCounts,
) -> None:
    runs = {
        row["id"]: row
        for row in tx.execute(
            "SELECT id, status, updated_at, parent_run_id, context_run_ids FROM runs"
            " WHERE project_id=?",
            (project_id,),
        ).rows
    }
    # Running or interrupted by a restart, and whatever those still read as context. A task
    # that failed or was cancelled expires like any other, with its saved progress.
    held = {
        row["id"]
        for row in tx.execute(
            "SELECT r.id FROM runs r JOIN run_checkpoints c ON c.run_id = r.id"
            " WHERE r.error=? OR r.paused IS NOT NULL",
            (INTERRUPTED,),
        ).rows
    }
    held |= {run_id for run_id, row in runs.items() if row["status"] in ACTIVE_STATUSES}
    queue = [run_id for run_id in held if run_id in runs]
    while queue:
        row = runs[queue.pop()]
        for other in [row["parent_run_id"], *json.loads(row["context_run_ids"] or "[]")]:
            if other in runs and other not in held:
                held.add(other)
                queue.append(other)
    for sql in (
        "SELECT run_id AS id FROM tasks WHERE run_id IS NOT NULL",
        "SELECT prototype_run_id AS id FROM specs WHERE prototype_run_id IS NOT NULL",
    ):
        held |= {row["id"] for row in tx.execute(sql).rows}

    def older(run_id: str, limit: datetime | None) -> bool:
        return limit is not None and datetime.fromisoformat(runs[run_id]["updated_at"]) < limit

    free = [run_id for run_id in runs if run_id not in held]
    expired = {run_id for run_id in free if older(run_id, runs_before)}
    trimmed = {run_id for run_id in free if older(run_id, events_before)} - expired
    for row in tx.execute(
        "SELECT e.run_id, e.type, COUNT(*) AS n FROM events e JOIN runs r ON r.id = e.run_id"
        " WHERE r.project_id=? GROUP BY e.run_id, e.type",
        (project_id,),
    ).rows:
        closing = row["type"] in CLOSING_EVENTS
        if row["run_id"] in expired or (row["run_id"] in trimmed and not closing):
            counts.events += row["n"]
    counts.runs = len(expired)
    if dry_run:
        return
    if trimmed:
        marks = ", ".join("?" for _ in CLOSING_EVENTS)
        tx.executemany(
            f"DELETE FROM events WHERE run_id=? AND type NOT IN ({marks})",
            [(run_id, *CLOSING_EVENTS) for run_id in trimmed],
        )
    if expired:
        ids = [(run_id,) for run_id in expired]
        for table in ("events", "approvals", "run_checkpoints", "run_turns"):
            tx.executemany(f"DELETE FROM {table} WHERE run_id=?", ids)
        tx.executemany("DELETE FROM runs WHERE id=?", ids)


def _prune_chats(
    tx: Transaction, project_id: str, before: datetime, dry_run: bool, counts: PruneCounts
) -> None:
    # A chat's own timestamp only moves when its title does, so the last message counts too.
    rows = tx.execute(
        "SELECT c.id, c.updated_at, MAX(m.created_at) AS last_at, COUNT(m.id) AS n FROM chats c"
        " LEFT JOIN chat_messages m ON m.chat_id = c.id WHERE c.project_id=?"
        " GROUP BY c.id, c.updated_at",
        (project_id,),
    ).rows
    expired = [
        row
        for row in rows
        if datetime.fromisoformat(row["updated_at"]) < before
        and (row["last_at"] is None or datetime.fromisoformat(row["last_at"]) < before)
    ]
    counts.chats = len(expired)
    counts.chat_messages = sum(row["n"] for row in expired)
    if dry_run or not expired:
        return
    ids = [(row["id"],) for row in expired]
    tx.executemany("DELETE FROM chat_messages WHERE chat_id=?", ids)
    tx.executemany("DELETE FROM chats WHERE id=?", ids)


def _spec_record(row: Row) -> SpecRecord:
    values = dict(row)
    values["rounds"] = json.loads(values["rounds"])
    values["feedback"] = json.loads(values["feedback"])
    if values["draft"] is not None:
        values["draft"] = json.loads(values["draft"])
    return SpecRecord(**values)


def _ci_watch(row: Row) -> CiWatch:
    values = dict(row)
    values["checks"] = json.loads(values["checks"])
    return CiWatch(**values)


def _task_record(row: Row) -> TaskRecord:
    values = dict(row)
    values["depends_on"] = json.loads(values["depends_on"])
    values["files"] = json.loads(values["files"])
    return TaskRecord(**values)


def _my_chats() -> tuple[str, tuple[str, ...]]:
    """A signed-in user reads their own chats, and others' only where the project shares."""
    mine, args = _mine()
    user = session_user()
    if user is None:
        return mine, args
    shared = "project_id IN (SELECT id FROM projects WHERE share_transcripts=1)"
    return f"{mine} AND (created_by IS NULL OR created_by=? OR {shared})", (*args, user.name)


def _mine_through_run() -> tuple[str, tuple[str, ...]]:
    mine, args = _mine()
    return (f" AND run_id IN (SELECT id FROM runs WHERE 1=1{mine})" if args else "", args)


def _shared_with(workspace: str) -> tuple[str, tuple[str, ...]]:
    """SQL for the items shared with the project that this folder works in."""
    project = current_project()
    if project is not None:
        return "shared=1 AND project_id=?", (project,)
    # Outside a request: the folder's own project, never every project's shared items.
    return (
        "shared=1 AND project_id IN (SELECT project_id FROM workspaces WHERE path=?)",
        (workspace,),
    )


def _mine_through_item() -> tuple[str, tuple[str, ...]]:
    mine, args = _mine()
    return (f" AND src IN (SELECT id FROM memory_items WHERE 1=1{mine})" if args else "", args)


def _usable(row: Row) -> bool:
    """A key belongs to its owner and the projects they share it with (ADR 0018)."""
    return may_use_owned(row["owner_id"], json.loads(row["shared_projects"] or "[]"))


def _is_secret_setting(key: str) -> bool:
    return key in ("github", "deploy") or key.startswith(("github:", "deploy:"))


def _approval(row: Row) -> ApprovalRecord:
    data = dict(row)
    data["arguments"] = json.loads(data["arguments"])
    return ApprovalRecord(**data)


def _provider_record(row: Row) -> ProviderRecord:
    data = dict(row)
    data["capabilities"] = json.loads(data.get("capabilities") or "{}")
    data["limits"] = json.loads(data.get("limits") or "{}")
    data["shared_projects"] = json.loads(data.get("shared_projects") or "[]")
    return ProviderRecord(**data)


def _run_record(row: Row) -> RunRecord:
    data = dict(row)
    data["agents"] = json.loads(data.get("agents") or "[]")
    data["paused"] = json.loads(data["paused"]) if data.get("paused") else None
    data["context_run_ids"] = json.loads(data.get("context_run_ids") or "[]")
    data["skills"] = json.loads(data.get("skills") or "[]")
    data["files"] = json.loads(data.get("files") or "[]")
    data["permissions"] = json.loads(data.get("permissions") or "{}")
    data["edges"] = json.loads(data.get("edges") or "[]")
    return RunRecord(**data)


def _mcp_record(row: Row) -> McpServerRecord:
    data = dict(row)
    for key in ("args", "env", "tools"):
        data[key] = json.loads(data[key])
    data["enabled"] = bool(data["enabled"])
    data["record_outcomes"] = bool(data["record_outcomes"])
    return McpServerRecord(**data)


def _workflow_record(row: Row) -> WorkflowRecord:
    data = dict(row)
    data["nodes"] = json.loads(data["nodes"])
    data["edges"] = json.loads(data["edges"])
    data["delegation"] = bool(data["delegation"])
    return WorkflowRecord(**data)


def _project_record(row: Row) -> ProjectRecord:
    data = dict(row)
    data["tier_providers"] = json.loads(data.get("tier_providers") or "{}")
    data["command_rules"] = json.loads(data.get("command_rules") or "[]")
    data["protected_paths"] = json.loads(data.get("protected_paths") or "[]")
    return ProjectRecord(**data)


def _agent_record(row: Row) -> AgentRecord:
    data = dict(row)
    data["tools"] = json.loads(data["tools"])
    data["skills"] = json.loads(data.get("skills") or "[]")
    data["requirements"] = json.loads(data.get("requirements") or "{}")
    data["params"] = json.loads(data.get("params") or "{}")
    data["fallback_provider_ids"] = json.loads(data.get("fallback_provider_ids") or "[]")
    return AgentRecord(**data)


def _record_memory_change(
    tx: Transaction,
    item_id: str,
    at: datetime,
    actor: str,
    action: str,
    before: MemoryItem | None,
    after: MemoryItem | None,
) -> None:
    tx.execute(
        "INSERT INTO memory_history (item_id, at, actor, action, before, after)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            item_id,
            at.isoformat(),
            actor,
            action,
            _memory_snapshot(before),
            _memory_snapshot(after),
        ),
    )


def _memory_snapshot(item: MemoryItem | None) -> str | None:
    if item is None:
        return None
    fields = {"kind", "title", "body", "paths", "confidence", "status", "shared"}
    return item.model_dump_json(include=fields)


def _memory_item_values(item: MemoryItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "workspace": item.workspace,
        "kind": item.kind.value,
        "title": item.title,
        "body": item.body,
        "paths": json.dumps(item.paths),
        "source": item.source.model_dump_json(exclude_none=True),
        "confidence": item.confidence,
        "status": item.status.value,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
        "shared": int(item.shared),
        "author": item.author,
    }


def _memory_item(row: Row) -> MemoryItem:
    data = dict(row)
    data["paths"] = json.loads(data["paths"])
    data["source"] = MemorySource.model_validate_json(data["source"])
    return MemoryItem.model_validate(data)


def _memory_edge(row: Row) -> MemoryEdge:
    data = dict(row)
    data["source"] = MemorySource.model_validate_json(data["source"])
    return MemoryEdge.model_validate(data)


class SqliteStorage(SqlStorage):
    """The embedded database: one file, no service to run."""

    def __init__(self, path: Path | str, secrets: SecretBox | None = None) -> None:
        db = SqliteDatabase(path)
        try:
            with db.lock:
                db_upgrade.prepare(db.connection, db.path, COLUMN_MIGRATIONS)
            migrations.migrate(db)
            with db.lock:
                db_upgrade.finish(db.connection)
                db.connection.commit()
        except Exception:
            db.close()
            raise
        super().__init__(db, secrets or SecretBox(Path(path).parent))

    def _after_encryption(self) -> None:
        # Rewrite the file, so the plain text doesn't linger in free pages or the journal.
        with self._db.lock:  # type: ignore[attr-defined]
            connection = self._db.connection  # type: ignore[attr-defined]
            connection.execute("VACUUM")
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()


class PostgresStorage(SqlStorage):
    """A shared PostgreSQL database, local or hosted."""

    def __init__(self, url: str, secrets: SecretBox | None = None) -> None:
        db = PostgresDatabase(url)
        try:
            migrations.migrate(db)
        except Exception:
            db.close()
            raise
        super().__init__(db, secrets or SecretBox(Settings().data_dir))


# The name services and tests have always used.
Storage = SqliteStorage


def open_storage(settings: Settings) -> StorageBackend:
    """PostgreSQL when AGENTFORGE_DATABASE_URL is set, otherwise the SQLite file in the data folder.

    Raises DatabaseConfigError for a bad URL and DatabaseUnavailableError when the server
    can't be reached; both messages are safe to show.
    """
    target = database_target(settings)
    secrets = SecretBox(settings.data_dir, settings.secret_key)
    if target is None:
        return SqliteStorage(settings.db_path, secrets)
    return PostgresStorage(target.url, secrets)
