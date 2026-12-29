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


# `baseline` only adds what is missing, so a later additive change runs it again.
MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "baseline schema", schema.baseline),
    Migration(2, "users and sessions", schema.baseline),
    Migration(3, "projects, roles and audit", schema.baseline),
    Migration(4, "provider owners", schema.baseline),
    Migration(5, "runs on device runners", schema.baseline),
    Migration(6, "project events and shared transcripts", schema.baseline),
    Migration(7, "product owner per project", schema.baseline),
    Migration(8, "specifications and clarification rounds", schema.baseline),
    Migration(9, "throwaway prototypes", schema.baseline),
    Migration(10, "specification files", schema.baseline),
    Migration(11, "owner sign-off", schema.baseline),
    Migration(12, "project task tracker", schema.baseline),
    Migration(13, "task claims", schema.baseline),
    Migration(14, "model tiers", schema.baseline),
    Migration(15, "task routing reasons", schema.baseline),
    Migration(16, "project checks", schema.baseline),
    Migration(17, "routing telemetry", schema.baseline),
    Migration(18, "command rules and action audit", schema.baseline),
    Migration(19, "pull request granularity", schema.baseline),
    Migration(20, "task worktrees", schema.baseline),
    Migration(21, "CI fix loop", schema.baseline),
    Migration(22, "team memory", schema.baseline),
    Migration(23, "merge policy", schema.baseline),
    Migration(24, "deployments", schema.baseline),
    Migration(25, "run error code", schema.add_missing_columns),
    Migration(26, "saved agent turns", schema.baseline),
    Migration(27, "paused runs", schema.add_missing_columns),
)
LATEST_VERSION = MIGRATIONS[-1].version


def migrate(db: Database) -> list[Migration]:
    """Bring the database to LATEST_VERSION. Returns the migrations that ran."""
    ran: list[Migration] = []
    with db.transaction() as tx:
        if db.dialect == POSTGRESQL:
            tx.execute("SELECT pg_advisory_xact_lock(?)", (LOCK_KEY,))
        tx.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        done = {row["version"] for row in tx.execute("SELECT version FROM schema_migrations").rows}
        newest = max(done, default=0)
        if newest > LATEST_VERSION:
            raise DatabaseTooNewError(
                f"This database was written by a newer AgentForge (schema {newest}; this one "
                f"knows {LATEST_VERSION}). Upgrade AgentForge to open it."
            )
        for migration in MIGRATIONS:
            if migration.version in done:
                continue
            logger.info("Applying database migration %s: %s", migration.version, migration.name)
            migration.apply(tx, db.dialect)
            tx.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (migration.version, migration.name, datetime.now(UTC).isoformat()),
            )
            ran.append(migration)
    return ran
