"""SQLite persistence behind a small async interface.

Calls run in a worker thread so the event loop is never blocked. This is the
only module that knows about SQL; replace it to change the storage backend.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from agentforge.models import (
    AgentRecord,
    ApprovalRecord,
    ApprovalStatus,
    ProviderRecord,
    RunEvent,
    RunRecord,
    RunStatus,
    WorkspaceRecord,
    utcnow,
)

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
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_used_at TEXT
);
"""

RUN_LIST_LIMIT = 100
# (column, definition) pairs added to `runs` after v0.1; applied to older databases.
RUN_COLUMN_MIGRATIONS = (
    ("input_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("output_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("mode", "TEXT NOT NULL DEFAULT 'single'"),
    ("agents", "TEXT NOT NULL DEFAULT '[]'"),
    ("parent_run_id", "TEXT"),
    ("context_run_ids", "TEXT NOT NULL DEFAULT '[]'"),
)
ACTIVE_STATUSES = (RunStatus.RUNNING.value, RunStatus.AWAITING_APPROVAL.value)


class Storage:
    def __init__(self, path: Path | str) -> None:
        self._path = str(path)
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._migrate()
            self._conn.commit()

    def _migrate(self) -> None:
        """Add columns introduced after a database was created (additive only)."""
        existing = {row["name"] for row in self._conn.execute("PRAGMA table_info(runs)")}
        for column, ddl in RUN_COLUMN_MIGRATIONS:
            if column not in existing:
                self._conn.execute(f"ALTER TABLE runs ADD COLUMN {column} {ddl}")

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

    # -- providers ---------------------------------------------------------

    async def add_provider(self, provider: ProviderRecord) -> ProviderRecord:
        await self._run(
            "INSERT INTO providers VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                provider.id,
                provider.name,
                provider.kind.value,
                provider.base_url,
                provider.model,
                provider.api_key,
                provider.created_at.isoformat(),
            ),
        )
        return provider

    async def update_provider(self, provider: ProviderRecord) -> ProviderRecord:
        await self._run(
            "UPDATE providers SET name=?, kind=?, base_url=?, model=?, api_key=? WHERE id=?",
            (
                provider.name,
                provider.kind.value,
                provider.base_url,
                provider.model,
                provider.api_key,
                provider.id,
            ),
        )
        return provider

    async def get_provider(self, provider_id: str) -> ProviderRecord | None:
        rows = await self._run("SELECT * FROM providers WHERE id=?", (provider_id,))
        return ProviderRecord(**dict(rows[0])) if rows else None

    async def list_providers(self) -> list[ProviderRecord]:
        rows = await self._run("SELECT * FROM providers ORDER BY created_at")
        return [ProviderRecord(**dict(row)) for row in rows]

    async def delete_provider(self, provider_id: str) -> None:
        await self._run("DELETE FROM providers WHERE id=?", (provider_id,))

    # -- runs --------------------------------------------------------------

    async def add_run(self, run: RunRecord) -> RunRecord:
        await self._run(
            "INSERT INTO runs (id, task, provider_id, workspace, status, result, error,"
            " created_at, updated_at, mode, agents, parent_run_id, context_run_ids)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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

    async def fail_interrupted_runs(self) -> None:
        """Mark runs and approvals left active by a previous process as finished."""
        now = utcnow().isoformat()
        await self._run(
            "UPDATE runs SET status=?, error=?, updated_at=? WHERE status IN (?, ?)",
            (RunStatus.FAILED.value, "Interrupted by server restart.", now, *ACTIVE_STATUSES),
        )
        await self._run(
            "UPDATE approvals SET status=?, decided_at=? WHERE status=?",
            (ApprovalStatus.EXPIRED.value, now, ApprovalStatus.PENDING.value),
        )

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
            "INSERT OR REPLACE INTO agents VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                agent.id,
                agent.name,
                agent.role.value,
                agent.provider_id,
                agent.instructions,
                json.dumps(agent.tools),
                agent.max_steps,
                agent.created_at.isoformat(),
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


def _run_record(row: sqlite3.Row) -> RunRecord:
    data = dict(row)
    data["agents"] = json.loads(data.get("agents") or "[]")
    data["context_run_ids"] = json.loads(data.get("context_run_ids") or "[]")
    return RunRecord(**data)


def _agent_record(row: sqlite3.Row) -> AgentRecord:
    data = dict(row)
    data["tools"] = json.loads(data["tools"])
    return AgentRecord(**data)
