"""Versioned, forward-only schema migrations for SQLite and PostgreSQL (ADR 0015).

Each migration has a number that only goes up. `schema_migrations` records which ones ran, so
opening a database applies exactly the missing ones, in order, and never undoes anything. A
database that has a migration this AgentForge doesn't know is refused rather than opened.

To change the schema, add a `Migration` with the next number and a function that takes the
transaction and the dialect ("sqlite" or "postgresql"). Keep it to additive changes where you
can; SQLite can't undo DDL inside a transaction, so write the steps to be safe to run again.
When you add one, also raise `db_upgrade.SCHEMA_VERSION` to the same number.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from agentforge import schema
from agentforge.database import POSTGRESQL, Database, Transaction
from agentforge.db_upgrade import DatabaseTooNewError

logger = logging.getLogger(__name__)

# Arbitrary, but the same everywhere: makes concurrent starts on PostgreSQL take turns.
LOCK_KEY = 726_202_501


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[Transaction, str], None]


def apply_users_projects_memberships(tx: Transaction, dialect: str) -> None:
    """Add users, projects, project_memberships tables and project_id columns."""
    for statement in schema.statements(dialect):
        if any(
            name in statement
            for name in (
                "CREATE TABLE IF NOT EXISTS users (",
                "CREATE TABLE IF NOT EXISTS projects (",
                "CREATE TABLE IF NOT EXISTS project_memberships (",
            )
        ):
            tx.execute(statement)
    schema.add_missing_columns(tx, dialect)


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "baseline schema", schema.baseline),
    Migration(2, "users, projects and memberships", apply_users_projects_memberships),
)
LATEST_VERSION = MIGRATIONS[-1].version
