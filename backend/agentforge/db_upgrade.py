"""Safe database upgrades: a schema version, a backup before changes, and restore.

`PRAGMA user_version` holds the schema version. When this AgentForge is about to change
an existing database (a newer schema version, or columns it will add), the file is
copied to `backups/` next to it first. A database written by a newer AgentForge is
refused instead of being opened by code that doesn't know it.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)

# Increase when a change can't be expressed as an added table or column.
SCHEMA_VERSION = 10
BACKUP_DIR = "backups"
KEEP_AUTOMATIC = 5
AUTOMATIC_PREFIX = "before-upgrade-"


class DatabaseTooNewError(RuntimeError):
    pass


def prepare(
    conn: sqlite3.Connection, path: str, columns: Iterable[tuple[str, str, str]]
) -> Path | None:
    """Call before creating or migrating tables. Returns the backup made, if any."""
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version > SCHEMA_VERSION:
        raise DatabaseTooNewError(
            f"{path} was written by a newer AgentForge (schema {version}; this one knows "
            f"{SCHEMA_VERSION}). Upgrade AgentForge, or restore a backup from before the "
            f"upgrade: agentforge restore <file in {BACKUP_DIR}/>"
        )
    if path == ":memory:" or not _has_tables(conn):
        return None  # a new database has nothing to lose
    if version == SCHEMA_VERSION and not _missing_columns(conn, columns):
        return None
    target = _backup_path(Path(path), f"{AUTOMATIC_PREFIX}v{version}")
    _copy(conn, target)
    logger.warning("Upgrading the database. A backup was saved to %s", target)
    _prune(target.parent)
    return target


def finish(conn: sqlite3.Connection) -> None:
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def backup(db_path: Path) -> Path:
    """Copy the database to the backups folder. Safe while AgentForge is running."""
    if not db_path.is_file():
        raise FileNotFoundError(f"There is no database at {db_path}.")
    target = _backup_path(db_path, "manual")
    with closing(sqlite3.connect(db_path)) as conn:
        _copy(conn, target)
    return target


def restore(db_path: Path, source: Path) -> Path | None:
    """Replace the database with `source`. Returns where the replaced database was saved.

    AgentForge must be stopped. The current database is backed up first, so a restore
    can itself be undone.
    """
    if not source.is_file():
        raise FileNotFoundError(f"There is no file at {source}.")
    with closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)) as check:
        try:
            healthy = check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            valid = healthy and _has_tables(check)
        except sqlite3.DatabaseError:
            valid = False
        if not valid:
            raise ValueError(f"{source} is not a usable AgentForge database.")
        saved = None
        if db_path.is_file():
            saved = _backup_path(db_path, "before-restore")
            with closing(sqlite3.connect(db_path)) as current:
                _copy(current, saved)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(db_path)) as live:
            check.backup(live)
    return saved


def _has_tables(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone()
    return row is not None


def _missing_columns(conn: sqlite3.Connection, columns: Iterable[tuple[str, str, str]]) -> bool:
    for table, column, _ in columns:
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            return True
    return False


def _backup_path(db_path: Path, label: str) -> Path:
    folder = db_path.parent / BACKUP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now(UTC):%Y%m%d-%H%M%S-%f}"
    return folder / f"{label}-{stamp}.db"


def _copy(conn: sqlite3.Connection, target: Path) -> None:
    # Backups contain API keys like the database itself: readable by the owner only.
    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(target)) as copy:
        conn.backup(copy)


def _prune(folder: Path) -> None:
    automatic = sorted(
        folder.glob(f"{AUTOMATIC_PREFIX}*.db"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    for old in automatic[KEEP_AUTOMATIC:]:
        old.unlink(missing_ok=True)
