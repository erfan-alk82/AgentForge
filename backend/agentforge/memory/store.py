"""SQLite persistence for the memory graph: items, links and change history."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from agentforge.memory.models import (
    MemoryChange,
    MemoryEdge,
    MemoryItem,
    MemorySource,
    MemoryStatus,
)
from agentforge.storage_contract import StorageBackend

SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_items (
    id TEXT PRIMARY KEY,
    workspace TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    paths TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL,
    confidence REAL NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS memory_items_workspace ON memory_items (workspace, status);
CREATE TABLE IF NOT EXISTS memory_edges (
    id TEXT PRIMARY KEY,
    workspace TEXT NOT NULL,
    src TEXT NOT NULL,
    dst TEXT NOT NULL,
    kind TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (src, dst, kind)
);
CREATE INDEX IF NOT EXISTS memory_edges_workspace ON memory_edges (workspace);
CREATE TABLE IF NOT EXISTS memory_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    before TEXT,
    after TEXT
);
CREATE INDEX IF NOT EXISTS memory_history_item ON memory_history (item_id, id);
"""

ITEM_COLUMNS = (
    "id, workspace, kind, title, body, paths, source, confidence, status, created_at, updated_at"
)


class MemoryStore:
    def __init__(self, storage: StorageBackend) -> None:
        self._storage = storage
        storage.ensure_schema(SCHEMA)

    # -- items -------------------------------------------------------------

    async def save(
        self,
        item: MemoryItem,
        *,
        actor: str,
        action: str,
        before: MemoryItem | None = None,
        at: datetime,
    ) -> MemoryItem:
        """Insert or replace an item and record the change, in one transaction."""

        def work(conn: sqlite3.Connection) -> None:
            conn.execute(
                f"INSERT OR REPLACE INTO memory_items ({ITEM_COLUMNS})"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                _item_row(item),
            )
            _record(conn, item.id, at, actor, action, before, item)

        await self._storage.transact(work)
        return item

    async def get(self, item_id: str) -> MemoryItem | None:
        rows = await self._query(f"SELECT {ITEM_COLUMNS} FROM memory_items WHERE id=?", (item_id,))
        return _item(rows[0]) if rows else None

    async def items(self, workspace: str, *, include_deleted: bool = False) -> list[MemoryItem]:
        sql = f"SELECT {ITEM_COLUMNS} FROM memory_items WHERE workspace=?"
        if not include_deleted:
            sql += f" AND status != '{MemoryStatus.DELETED.value}'"
        rows = await self._query(sql + " ORDER BY updated_at DESC", (workspace,))
        return [_item(row) for row in rows]

    async def purge(self, item_id: str, *, actor: str, at: datetime) -> None:
        """Remove an item, its links and its past versions for good.

        Only a 'purged' entry without content stays, so the removal itself is on record.
        """

        def work(conn: sqlite3.Connection) -> None:
            conn.execute("DELETE FROM memory_items WHERE id=?", (item_id,))
            conn.execute("DELETE FROM memory_history WHERE item_id=?", (item_id,))
            conn.execute("DELETE FROM memory_edges WHERE src=? OR dst=?", (item_id, item_id))
            _record(conn, item_id, at, actor, "purged", None, None)

        await self._storage.transact(work)

    async def history(self, item_id: str) -> list[MemoryChange]:
        rows = await self._query(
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

    # -- edges -------------------------------------------------------------

    async def add_edge(self, edge: MemoryEdge) -> bool:
        """Store a link; False when the same link already exists."""

        def work(conn: sqlite3.Connection) -> bool:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO memory_edges"
                " (id, workspace, src, dst, kind, source, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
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
            return cursor.rowcount > 0

        return await self._storage.transact(work)

    async def remove_edge(self, edge_id: str) -> MemoryEdge | None:
        rows = await self._query("SELECT * FROM memory_edges WHERE id=?", (edge_id,))
        if not rows:
            return None
        await self._query("DELETE FROM memory_edges WHERE id=?", (edge_id,))
        return _edge(rows[0])

    async def edges(self, workspace: str) -> list[MemoryEdge]:
        rows = await self._query(
            "SELECT * FROM memory_edges WHERE workspace=? ORDER BY created_at", (workspace,)
        )
        return [_edge(row) for row in rows]

    async def workspaces(self) -> list[str]:
        rows = await self._query("SELECT DISTINCT workspace FROM memory_items ORDER BY workspace")
        return [row["workspace"] for row in rows]

    async def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        return await self._storage.transact(lambda conn: conn.execute(sql, params).fetchall())


def _record(
    conn: sqlite3.Connection,
    item_id: str,
    at: datetime,
    actor: str,
    action: str,
    before: MemoryItem | None,
    after: MemoryItem | None,
) -> None:
    conn.execute(
        "INSERT INTO memory_history (item_id, at, actor, action, before, after)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            item_id,
            at.isoformat(),
            actor,
            action,
            _snapshot(before),
            _snapshot(after),
        ),
    )


def _snapshot(item: MemoryItem | None) -> str | None:
    if item is None:
        return None
    fields = {"kind", "title", "body", "paths", "confidence", "status"}
    return item.model_dump_json(include=fields)


def _item_row(item: MemoryItem) -> tuple[Any, ...]:
    return (
        item.id,
        item.workspace,
        item.kind.value,
        item.title,
        item.body,
        json.dumps(item.paths),
        item.source.model_dump_json(exclude_none=True),
        item.confidence,
        item.status.value,
        item.created_at.isoformat(),
        item.updated_at.isoformat(),
    )


def _item(row: sqlite3.Row) -> MemoryItem:
    data = dict(row)
    data["paths"] = json.loads(data["paths"])
    data["source"] = MemorySource.model_validate_json(data["source"])
    return MemoryItem.model_validate(data)


def _edge(row: sqlite3.Row) -> MemoryEdge:
    data = dict(row)
    data["source"] = MemorySource.model_validate_json(data["source"])
    return MemoryEdge.model_validate(data)
