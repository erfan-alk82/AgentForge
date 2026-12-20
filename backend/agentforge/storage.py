"""The embedded SQLite implementation of the storage contract (storage_contract.py).

Calls run in a worker thread so the event loop is never blocked. This module
and memory/store.py (which uses `ensure_schema` and `transact`) are the only
ones that know about SQL; other backends implement the same contract.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

from agentforge import db_upgrade
from agentforge.models import (
    AgentRecord,
    ApprovalRecord,
    ApprovalStatus,
    ChatMessageRecord,
    ChatRecord,
    McpServerRecord,
    ProviderRecord,
    ProviderUsage,
    RunEvent,
    RunRecord,
    RunStatus,
    SkillRecord,
    SkillSourceRecord,
    WorkflowRecord,
    WorkspaceRecord,
    utcnow,
)
from agentforge.storage_contract import INTERRUPTED, RUN_LIST_LIMIT

SCHEMA = """
CREATE TABLE IF NOT EXISTS providers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    base_url TEXT NOT NULL,
    model TEXT NOT NULL,
    api_key TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS provider_usage (
    provider_id TEXT NOT NULL,
    day TEXT NOT NULL,
    requests INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (provider_id, day)
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    task TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    workspace TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'single',
    agents TEXT NOT NULL DEFAULT '[]',
    parent_run_id TEXT,
    context_run_ids TEXT NOT NULL DEFAULT '[]'
);
-- Where a team run is, so it can resume after a restart (agent/graph.py, ADR 0013).
CREATE TABLE IF NOT EXISTS run_checkpoints (
    run_id TEXT PRIMARY KEY,
    setup TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    type TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    arguments TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    provider_id TEXT,
    instructions TEXT NOT NULL DEFAULT '',
    tools TEXT NOT NULL DEFAULT '[]',
    max_steps INTEGER NOT NULL DEFAULT 25,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflows (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    nodes TEXT NOT NULL DEFAULT '[]',
    edges TEXT NOT NULL DEFAULT '[]',
    delegation INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS skills (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    body TEXT NOT NULL,
    source TEXT NOT NULL,
    source_url TEXT,
    installed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS skill_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_id TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS skill_versions_by_skill ON skill_versions (skill_id, id);
CREATE TABLE IF NOT EXISTS skill_sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    location TEXT NOT NULL,
    ref TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_chat ON chat_messages(chat_id, created_at);
CREATE TABLE IF NOT EXISTS mcp_servers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    command TEXT NOT NULL,
    args TEXT NOT NULL DEFAULT '[]',
    env TEXT NOT NULL DEFAULT '{}',
    enabled INTEGER NOT NULL DEFAULT 1,
    tools TEXT NOT NULL DEFAULT '[]',
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    record_outcomes INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_used_at TEXT
);
"""

T = TypeVar("T")
# (table, column, definition) added after v0.1; applied to older databases.
COLUMN_MIGRATIONS = (
    ("runs", "input_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("runs", "output_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("runs", "mode", "TEXT NOT NULL DEFAULT 'single'"),
    ("runs", "agents", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "parent_run_id", "TEXT"),
    ("runs", "context_run_ids", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "workflow_id", "TEXT"),
    ("runs", "workflow_name", "TEXT"),
    ("runs", "skills", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "files", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "permissions", "TEXT NOT NULL DEFAULT '{}'"),
    ("runs", "edges", "TEXT NOT NULL DEFAULT '[]'"),
    ("agents", "description", "TEXT NOT NULL DEFAULT ''"),
    ("agents", "skills", "TEXT NOT NULL DEFAULT '[]'"),
    ("agents", "requirements", "TEXT NOT NULL DEFAULT '{}'"),
    ("skills", "source_ref", "TEXT"),
    ("skills", "author", "TEXT"),
    ("skills", "license", "TEXT"),
    ("providers", "capabilities", "TEXT NOT NULL DEFAULT '{}'"),
    ("providers", "limits", "TEXT NOT NULL DEFAULT '{}'"),
    ("providers", "fallback_provider_id", "TEXT"),
    ("skills", "pinned", "INTEGER NOT NULL DEFAULT 0"),
    ("mcp_servers", "record_outcomes", "INTEGER NOT NULL DEFAULT 0"),
    ("agents", "params", "TEXT NOT NULL DEFAULT '{}'"),
    ("agents", "fallback_provider_ids", "TEXT NOT NULL DEFAULT '[]'"),
)
ACTIVE_STATUSES = (RunStatus.RUNNING.value, RunStatus.AWAITING_APPROVAL.value)


class SqliteStorage:
    def __init__(self, path: Path | str) -> None:
        self._path = str(path)
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            try:
                db_upgrade.prepare(self._conn, self._path, COLUMN_MIGRATIONS)
            except Exception:
                self._conn.close()
                raise
            self._conn.executescript(SCHEMA)
            self._migrate()
            db_upgrade.finish(self._conn)
            self._conn.commit()

    def _migrate(self) -> None:
        """Add columns introduced after a database was created (additive only)."""
        for table, column, ddl in COLUMN_MIGRATIONS:
            existing = {row["name"] for row in self._conn.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- low-level helpers -------------------------------------------------

    def _execute(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            self._conn.commit()
            return rows

    async def _run(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        return await asyncio.to_thread(self._execute, sql, params)

    def ensure_schema(self, script: str) -> None:
        """Create tables owned by another storage module (CREATE ... IF NOT EXISTS)."""
        with self._lock:
            self._conn.executescript(script)
            self._conn.commit()

    async def transact(self, work: Callable[[sqlite3.Connection], T]) -> T:
        """Run `work` on the connection as one transaction, in a worker thread."""

        def run() -> T:
            with self._lock:
                try:
                    result = work(self._conn)
                except BaseException:
                    self._conn.rollback()
                    raise
                self._conn.commit()
                return result

        return await asyncio.to_thread(run)

    # -- providers ---------------------------------------------------------

    async def add_provider(self, provider: ProviderRecord) -> ProviderRecord:
        await self._run(
            "INSERT INTO providers (id, name, kind, base_url, model, api_key, created_at,"
            " capabilities, limits, fallback_provider_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                provider.id,
                provider.name,
                provider.kind.value,
                provider.base_url,
                provider.model,
                provider.api_key,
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
                provider.api_key,
                provider.capabilities.model_dump_json(exclude_none=True),
                provider.limits.model_dump_json(exclude_none=True),
                provider.fallback_provider_id,
                provider.id,
            ),
        )
        return provider

    async def add_provider_usage(
        self, provider_id: str, day: str, input_tokens: int, output_tokens: int, cost: float
    ) -> None:
        """Count one model call against the provider's usage for `day` (UTC, YYYY-MM-DD)."""
        await self._run(
            "INSERT INTO provider_usage (provider_id, day, requests, input_tokens,"
            " output_tokens, cost) VALUES (?, ?, 1, ?, ?, ?)"
            " ON CONFLICT (provider_id, day) DO UPDATE SET requests = requests + 1,"
            " input_tokens = input_tokens + excluded.input_tokens,"
            " output_tokens = output_tokens + excluded.output_tokens,"
            " cost = cost + excluded.cost",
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
        return _provider_record(rows[0]) if rows else None

    async def list_providers(self) -> list[ProviderRecord]:
        rows = await self._run("SELECT * FROM providers ORDER BY created_at")
        return [_provider_record(row) for row in rows]

    async def delete_provider(self, provider_id: str) -> None:
        await self._run("DELETE FROM providers WHERE id=?", (provider_id,))
        # Providers that fell back to this one now have no fallback.
        await self._run(
            "UPDATE providers SET fallback_provider_id=NULL WHERE fallback_provider_id=?",
            (provider_id,),
        )

    # -- runs --------------------------------------------------------------

    async def add_run(self, run: RunRecord) -> RunRecord:
        await self._run(
            "INSERT INTO runs (id, task, provider_id, workspace, status, result, error,"
            " created_at, updated_at, mode, agents, parent_run_id, context_run_ids,"
            " workflow_id, workflow_name, skills, files, permissions, edges)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run.id,
                run.task,
                run.provider_id,
                run.workspace,
                run.status.value,
                run.result,
                run.error,
                run.created_at.isoformat(),
                run.updated_at.isoformat(),
                run.mode.value,
                json.dumps([agent.model_dump() for agent in run.agents]),
                run.parent_run_id,
                json.dumps(run.context_run_ids),
                run.workflow_id,
                run.workflow_name,
                json.dumps(run.skills),
                json.dumps(run.files),
                run.permissions.model_dump_json(),
                json.dumps(run.edges),
            ),
        )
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

    async def update_run_usage(self, run_id: str, input_tokens: int, output_tokens: int) -> None:
        await self._run(
            "UPDATE runs SET input_tokens=?, output_tokens=? WHERE id=?",
            (input_tokens, output_tokens, run_id),
        )

    async def get_run(self, run_id: str) -> RunRecord | None:
        rows = await self._run("SELECT * FROM runs WHERE id=?", (run_id,))
        return _run_record(rows[0]) if rows else None

    async def list_runs(self, limit: int = RUN_LIST_LIMIT) -> list[RunRecord]:
        rows = await self._run("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))
        return [_run_record(row) for row in rows]

    async def fail_interrupted_runs(self) -> list[str]:
        """Mark runs and approvals left active by a previous process as finished.

        Returns the ids of the interrupted runs, so their event streams can be closed.
        """
        now = utcnow().isoformat()
        rows = await self._run("SELECT id FROM runs WHERE status IN (?, ?)", ACTIVE_STATUSES)
        await self._run(
            "UPDATE runs SET status=?, error=?, updated_at=? WHERE status IN (?, ?)",
            (RunStatus.FAILED.value, INTERRUPTED, now, *ACTIVE_STATUSES),
        )
        await self._run(
            "UPDATE approvals SET status=?, decided_at=? WHERE status=?",
            (ApprovalStatus.EXPIRED.value, now, ApprovalStatus.PENDING.value),
        )
        return [row["id"] for row in rows]

    async def reopen_run(self, run_id: str) -> None:
        """Set an interrupted run running again (resume)."""
        await self._run(
            "UPDATE runs SET status=?, error=NULL, updated_at=? WHERE id=?",
            (RunStatus.RUNNING.value, utcnow().isoformat(), run_id),
        )

    # -- checkpoints ---------------------------------------------------------

    async def save_checkpoint_setup(self, run_id: str, setup: dict[str, Any]) -> None:
        await self._run(
            "INSERT OR REPLACE INTO run_checkpoints (run_id, setup, state, updated_at) "
            "VALUES (?, ?, '{}', ?)",
            (run_id, json.dumps(setup), utcnow().isoformat()),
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

    async def checkpointed_run_ids(self) -> set[str]:
        rows = await self._run("SELECT run_id FROM run_checkpoints")
        return {row["run_id"] for row in rows}

    # -- events ------------------------------------------------------------

    async def add_event(self, run_id: str, event_type: str, data: dict[str, Any]) -> RunEvent:
        def insert() -> RunEvent:
            with self._lock:
                (seq,) = self._conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE run_id=?", (run_id,)
                ).fetchone()
                event = RunEvent(
                    run_id=run_id, seq=seq, type=event_type, data=data, created_at=utcnow()
                )
                self._conn.execute(
                    "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
                    (run_id, seq, event_type, json.dumps(data), event.created_at.isoformat()),
                )
                self._conn.commit()
                return event

        return await asyncio.to_thread(insert)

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
        await self._run(
            "INSERT INTO approvals VALUES (?, ?, ?, ?, ?, ?, ?)",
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
        return approval

    async def decide_approval(self, approval_id: str, status: ApprovalStatus) -> None:
        await self._run(
            "UPDATE approvals SET status=?, decided_at=? WHERE id=?",
            (status.value, utcnow().isoformat(), approval_id),
        )

    async def get_approval(self, approval_id: str) -> ApprovalRecord | None:
        rows = await self._run("SELECT * FROM approvals WHERE id=?", (approval_id,))
        return _approval(rows[0]) if rows else None

    async def run_statistics(self, *, since: str, failures: int) -> dict[str, Any]:
        """Aggregates for the monitoring page (one round trip per query, all bounded)."""

        def query() -> dict[str, Any]:
            with self._lock:
                c = self._conn
                by_status = dict(c.execute("SELECT status, COUNT(*) FROM runs GROUP BY status"))
                by_mode = dict(c.execute("SELECT mode, COUNT(*) FROM runs GROUP BY mode"))
                tokens = c.execute(
                    "SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0) FROM runs"
                ).fetchone()
                by_provider = c.execute(
                    "SELECT p.id, COALESCE(p.name, '(deleted provider)'), COALESCE(p.model, ''),"
                    " COUNT(*), SUM(r.input_tokens), SUM(r.output_tokens)"
                    " FROM runs r LEFT JOIN providers p ON p.id = r.provider_id"
                    " GROUP BY r.provider_id ORDER BY SUM(r.input_tokens + r.output_tokens) DESC"
                ).fetchall()
                duration = c.execute(
                    "SELECT AVG((julianday(updated_at) - julianday(created_at)) * 86400)"
                    " FROM runs WHERE status = 'completed'"
                ).fetchone()[0]
                activity = c.execute(
                    "SELECT substr(created_at, 1, 10) AS day, COUNT(*),"
                    " SUM(status = 'failed'), SUM(input_tokens + output_tokens)"
                    " FROM runs WHERE substr(created_at, 1, 10) >= ? GROUP BY day ORDER BY day",
                    (since,),
                ).fetchall()
                failed = c.execute(
                    "SELECT id, task, error, updated_at FROM runs WHERE status = 'failed'"
                    " ORDER BY updated_at DESC LIMIT ?",
                    (failures,),
                ).fetchall()
                pending = c.execute(
                    "SELECT COUNT(*) FROM approvals WHERE status = 'pending'"
                ).fetchone()[0]
            return {
                "runs_by_status": by_status,
                "runs_by_mode": by_mode,
                "total_runs": sum(by_status.values()),
                "tokens": {"input": tokens[0], "output": tokens[1]},
                "by_provider": [
                    {
                        "provider_id": row[0],
                        "name": row[1],
                        "model": row[2],
                        "runs": row[3],
                        "input_tokens": row[4] or 0,
                        "output_tokens": row[5] or 0,
                    }
                    for row in by_provider
                ],
                "avg_duration_s": round(duration, 1) if duration is not None else None,
                "activity": [
                    {"day": r[0], "runs": r[1], "failed": r[2] or 0, "tokens": r[3] or 0}
                    for r in activity
                ],
                "recent_failures": [
                    {"id": r[0], "task": r[1], "error": r[2], "at": r[3]} for r in failed
                ],
                "pending_approvals": pending,
            }

        return await asyncio.to_thread(query)

    # -- agents and settings -----------------------------------------------

    async def save_agent(self, agent: AgentRecord) -> AgentRecord:
        await self._run(
            "INSERT OR REPLACE INTO agents (id, name, role, provider_id, instructions, tools,"
            " max_steps, created_at, description, skills, requirements, params,"
            " fallback_provider_ids) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                agent.id,
                agent.name,
                agent.role.value,
                agent.provider_id,
                agent.instructions,
                json.dumps(agent.tools),
                agent.max_steps,
                agent.created_at.isoformat(),
                agent.description,
                json.dumps(agent.skills),
                agent.requirements.model_dump_json(),
                agent.params.model_dump_json(exclude_defaults=True),
                json.dumps(agent.fallback_provider_ids),
            ),
        )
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
        return json.loads(rows[0]["value"]) if rows else None

    async def set_setting(self, key: str, value: Any) -> None:
        await self._run(
            "INSERT OR REPLACE INTO app_settings VALUES (?, ?)", (key, json.dumps(value))
        )

    # -- workflows and skills ------------------------------------------------

    async def save_workflow(self, workflow: WorkflowRecord) -> WorkflowRecord:
        await self._run(
            "INSERT OR REPLACE INTO workflows VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                workflow.id,
                workflow.name,
                workflow.description,
                json.dumps([node.model_dump() for node in workflow.nodes]),
                json.dumps([edge.model_dump() for edge in workflow.edges]),
                int(workflow.delegation),
                workflow.created_at.isoformat(),
                workflow.updated_at.isoformat(),
            ),
        )
        return workflow

    async def list_workflows(self) -> list[WorkflowRecord]:
        rows = await self._run("SELECT * FROM workflows ORDER BY created_at")
        return [_workflow_record(row) for row in rows]

    async def get_workflow(self, workflow_id: str) -> WorkflowRecord | None:
        rows = await self._run("SELECT * FROM workflows WHERE id=?", (workflow_id,))
        return _workflow_record(rows[0]) if rows else None

    async def delete_workflow(self, workflow_id: str) -> None:
        await self._run("DELETE FROM workflows WHERE id=?", (workflow_id,))

    async def save_skill(self, skill: SkillRecord) -> SkillRecord:
        await self._run(
            "INSERT OR REPLACE INTO skills (id, name, description, body, source, source_url,"
            " installed_at, source_ref, author, license, pinned)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                skill.id,
                skill.name,
                skill.description,
                skill.body,
                skill.source,
                skill.source_url,
                skill.installed_at.isoformat(),
                skill.source_ref,
                skill.author,
                skill.license,
                int(skill.pinned),
            ),
        )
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
        await self._run(
            "INSERT OR REPLACE INTO skill_sources (id, name, kind, location, ref, path,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                source.id,
                source.name,
                source.kind,
                source.location,
                source.ref,
                source.path,
                source.created_at.isoformat(),
            ),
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
        rows = await self._run(
            "SELECT workspace, COUNT(*) AS n, MAX(created_at) AS last FROM runs GROUP BY workspace"
        )
        return {row["workspace"]: (row["n"], row["last"]) for row in rows}

    async def list_runs_in_workspace(self, path: str, limit: int = 20) -> list[RunRecord]:
        rows = await self._run(
            "SELECT * FROM runs WHERE workspace=? ORDER BY created_at DESC LIMIT ?", (path, limit)
        )
        return [_run_record(row) for row in rows]

    # -- chats ---------------------------------------------------------------

    async def save_chat(self, chat: ChatRecord) -> ChatRecord:
        await self._run(
            "INSERT OR REPLACE INTO chats VALUES (?, ?, ?, ?, ?)",
            (
                chat.id,
                chat.title,
                chat.provider_id,
                chat.created_at.isoformat(),
                chat.updated_at.isoformat(),
            ),
        )
        return chat

    async def list_chats(self, limit: int = RUN_LIST_LIMIT) -> list[ChatRecord]:
        rows = await self._run("SELECT * FROM chats ORDER BY updated_at DESC LIMIT ?", (limit,))
        return [ChatRecord(**dict(row)) for row in rows]

    async def get_chat(self, chat_id: str) -> ChatRecord | None:
        rows = await self._run("SELECT * FROM chats WHERE id=?", (chat_id,))
        return ChatRecord(**dict(rows[0])) if rows else None

    async def delete_chat(self, chat_id: str) -> None:
        await self._run("DELETE FROM chat_messages WHERE chat_id=?", (chat_id,))
        await self._run("DELETE FROM chats WHERE id=?", (chat_id,))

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
            "SELECT * FROM chat_messages WHERE chat_id=? ORDER BY created_at, rowid", (chat_id,)
        )
        return [ChatMessageRecord(**dict(row)) for row in rows]

    # -- MCP servers ---------------------------------------------------------

    async def save_mcp_server(self, server: McpServerRecord) -> McpServerRecord:
        await self._run(
            "INSERT OR REPLACE INTO mcp_servers (id, name, command, args, env, enabled, tools,"
            " last_error, created_at, updated_at, record_outcomes)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                server.id,
                server.name,
                server.command,
                json.dumps(server.args),
                json.dumps(server.env),
                int(server.enabled),
                json.dumps([tool.model_dump() for tool in server.tools]),
                server.last_error,
                server.created_at.isoformat(),
                server.updated_at.isoformat(),
                int(server.record_outcomes),
            ),
        )
        return server

    async def list_mcp_servers(self) -> list[McpServerRecord]:
        rows = await self._run("SELECT * FROM mcp_servers ORDER BY created_at")
        return [_mcp_record(row) for row in rows]

    async def get_mcp_server(self, server_id: str) -> McpServerRecord | None:
        rows = await self._run("SELECT * FROM mcp_servers WHERE id=?", (server_id,))
        return _mcp_record(rows[0]) if rows else None

    async def delete_mcp_server(self, server_id: str) -> None:
        await self._run("DELETE FROM mcp_servers WHERE id=?", (server_id,))

    # -- workspaces --------------------------------------------------------

    async def add_workspace(self, workspace: WorkspaceRecord) -> WorkspaceRecord:
        await self._run(
            "INSERT INTO workspaces (id, name, path, created_at) VALUES (?, ?, ?, ?)",
            (workspace.id, workspace.name, workspace.path, workspace.created_at.isoformat()),
        )
        return workspace

    async def list_workspaces(self) -> list[WorkspaceRecord]:
        rows = await self._run(
            "SELECT * FROM workspaces ORDER BY last_used_at IS NULL, last_used_at DESC, name"
        )
        return [WorkspaceRecord(**dict(row)) for row in rows]

    async def get_workspace(self, workspace_id: str) -> WorkspaceRecord | None:
        rows = await self._run("SELECT * FROM workspaces WHERE id=?", (workspace_id,))
        return WorkspaceRecord(**dict(rows[0])) if rows else None

    async def find_workspace_by_path(self, path: str) -> WorkspaceRecord | None:
        rows = await self._run("SELECT * FROM workspaces WHERE path=?", (path,))
        return WorkspaceRecord(**dict(rows[0])) if rows else None

    async def rename_workspace(self, workspace_id: str, name: str) -> None:
        await self._run("UPDATE workspaces SET name=? WHERE id=?", (name, workspace_id))

    async def touch_workspace(self, workspace_id: str) -> None:
        await self._run(
            "UPDATE workspaces SET last_used_at=? WHERE id=?",
            (utcnow().isoformat(), workspace_id),
        )

    async def delete_workspace(self, workspace_id: str) -> None:
        await self._run("DELETE FROM workspaces WHERE id=?", (workspace_id,))

    async def list_approvals(self, status: ApprovalStatus | None = None) -> list[ApprovalRecord]:
        if status is None:
            rows = await self._run("SELECT * FROM approvals ORDER BY created_at DESC")
        else:
            rows = await self._run(
                "SELECT * FROM approvals WHERE status=? ORDER BY created_at", (status.value,)
            )
        return [_approval(row) for row in rows]


def _approval(row: sqlite3.Row) -> ApprovalRecord:
    data = dict(row)
    data["arguments"] = json.loads(data["arguments"])
    return ApprovalRecord(**data)


def _provider_record(row: sqlite3.Row) -> ProviderRecord:
    data = dict(row)
    data["capabilities"] = json.loads(data.get("capabilities") or "{}")
    data["limits"] = json.loads(data.get("limits") or "{}")
    return ProviderRecord(**data)


def _run_record(row: sqlite3.Row) -> RunRecord:
    data = dict(row)
    data["agents"] = json.loads(data.get("agents") or "[]")
    data["context_run_ids"] = json.loads(data.get("context_run_ids") or "[]")
    data["skills"] = json.loads(data.get("skills") or "[]")
    data["files"] = json.loads(data.get("files") or "[]")
    data["permissions"] = json.loads(data.get("permissions") or "{}")
    data["edges"] = json.loads(data.get("edges") or "[]")
    return RunRecord(**data)


def _mcp_record(row: sqlite3.Row) -> McpServerRecord:
    data = dict(row)
    for key in ("args", "env", "tools"):
        data[key] = json.loads(data[key])
    data["enabled"] = bool(data["enabled"])
    data["record_outcomes"] = bool(data["record_outcomes"])
    return McpServerRecord(**data)


def _workflow_record(row: sqlite3.Row) -> WorkflowRecord:
    data = dict(row)
    data["nodes"] = json.loads(data["nodes"])
    data["edges"] = json.loads(data["edges"])
    data["delegation"] = bool(data["delegation"])
    return WorkflowRecord(**data)


def _agent_record(row: sqlite3.Row) -> AgentRecord:
    data = dict(row)
    data["tools"] = json.loads(data["tools"])
    data["skills"] = json.loads(data.get("skills") or "[]")
    data["requirements"] = json.loads(data.get("requirements") or "{}")
    data["params"] = json.loads(data.get("params") or "{}")
    data["fallback_provider_ids"] = json.loads(data.get("fallback_provider_ids") or "[]")
    return AgentRecord(**data)


# The name services and tests have always used.
Storage = SqliteStorage
