"""Persistence for the memory graph: items, links and change history.

The tables are created by the schema migrations (schema.py).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from agentforge.database import Row, Transaction, upsert
from agentforge.memory.models import (
    MemoryChange,
    MemoryEdge,
    MemoryItem,
    MemorySource,
    MemoryStatus,
)
from agentforge.storage_contract import StorageBackend

ITEM_COLUMNS = (
    "id, workspace, kind, title, body, paths, source, confidence, status, created_at, updated_at"
)


class MemoryStore:
    def __init__(self, storage: StorageBackend) -> None:
        self._storage = storage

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

        def work(tx: Transaction) -> None:
            tx.execute(*upsert("memory_items", _item_values(item), ("id",)))
            _record(tx, item.id, at, actor, action, before, item)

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

        def work(tx: Transaction) -> None:
            tx.execute("DELETE FROM memory_items WHERE id=?", (item_id,))
            tx.execute("DELETE FROM memory_history WHERE item_id=?", (item_id,))
            tx.execute("DELETE FROM memory_edges WHERE src=? OR dst=?", (item_id, item_id))
            _record(tx, item_id, at, actor, "purged", None, None)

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

        def work(tx: Transaction) -> bool:
            result = tx.execute(
                "INSERT INTO memory_edges"
                " (id, workspace, src, dst, kind, source, created_at)"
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

    async def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[Row]:
        return await self._storage.transact(lambda tx: tx.execute(sql, params).rows)


def _record(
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
            _snapshot(before),
            _snapshot(after),
        ),
    )


def _snapshot(item: MemoryItem | None) -> str | None:
    if item is None:
        return None
    fields = {"kind", "title", "body", "paths", "confidence", "status"}
    return item.model_dump_json(include=fields)


def _item_values(item: MemoryItem) -> dict[str, Any]:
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
    }


def _item(row: Row) -> MemoryItem:
    data = dict(row)
    data["paths"] = json.loads(data["paths"])
    data["source"] = MemorySource.model_validate_json(data["source"])
    return MemoryItem.model_validate(data)


def _edge(row: Row) -> MemoryEdge:
    data = dict(row)
    data["source"] = MemorySource.model_validate_json(data["source"])
    return MemoryEdge.model_validate(data)
