"""Copy an existing SQLite database into an empty PostgreSQL database (#67).

The copy runs in one PostgreSQL transaction, so a failure leaves the target untouched and the
command can simply be run again. The SQLite file is backed up first, row counts are checked
before the transaction commits, and a dry run only reads.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from agentforge import db_upgrade
from agentforge.database import PostgresDatabase, Transaction, require_psycopg
from agentforge.db_config import parse_database_url
from agentforge.schema import DATA_TABLES, IDENTITY_TABLES
from agentforge.storage import PostgresStorage, SqliteStorage

BATCH_ROWS = 500


class MigrationError(RuntimeError):
    """The copy can't go ahead, or didn't verify. The message says what to do."""


@dataclass
class TableReport:
    table: str
    source_rows: int
    # Rows already in the target before the copy; None when it has no such table yet.
    target_rows: int | None = None


@dataclass
class MigrationReport:
    tables: list[TableReport]
    dry_run: bool
    backup: Path | None = None
    # The target already held exactly this data (an earlier run finished).
    already_done: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def total_rows(self) -> int:
        return sum(entry.source_rows for entry in self.tables)


def migrate_to_postgres(
    source: Path,
    target_url: str,
    *,
    dry_run: bool = False,
    progress: Callable[[str], None] = lambda message: None,
) -> MigrationReport:
    """Copy every table from the SQLite file at `source` into the PostgreSQL database."""
    if not source.is_file():
        raise MigrationError(f"There is no SQLite database at {source}.")
    target = parse_database_url(target_url)
    require_psycopg()  # before anything is backed up or changed

    backup: Path | None = None
    if not dry_run:
        backup = db_upgrade.backup(source)
        progress(f"Backed up {source} to {backup}")
        # An older file is brought to the current schema first (this also backs it up).
        SqliteStorage(source).close()

    with closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)) as origin:
        report = MigrationReport(
            [TableReport(table, _count_sqlite(origin, table)) for table in DATA_TABLES],
            dry_run,
            backup,
        )
        if dry_run:
            _describe_target(target.url, report)
            return report

        # Creates the tables when the database is new; a no-op otherwise.
        PostgresStorage(target.url).close()
        database = PostgresDatabase(target.url, min_size=1, max_size=1)
        try:
            with database.transaction() as tx:
                _copy_all(origin, tx, report, progress)
        finally:
            database.close()
    return report


def _copy_all(
    origin: sqlite3.Connection,
    tx: Transaction,
    report: MigrationReport,
    progress: Callable[[str], None],
) -> None:
    for entry in report.tables:
        entry.target_rows = _count(tx, entry.table)
    wanted = {entry.table: entry.source_rows for entry in report.tables}
    present = {entry.table: entry.target_rows or 0 for entry in report.tables}
    if any(present.values()):
        if present == wanted:
            report.already_done = True
            return
        filled = ", ".join(f"{table} ({rows})" for table, rows in present.items() if rows)
        raise MigrationError(
            "The PostgreSQL database already has data: "
            f"{filled}. Copy into an empty database, or drop its tables first."
        )
    for entry in report.tables:
        progress(f"Copying {entry.table}: {entry.source_rows} rows")
        _copy_table(origin, tx, entry.table)
    for table in IDENTITY_TABLES:
        tx.execute(
            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'),"
            f" COALESCE((SELECT MAX(id) FROM {table}), 1),"
            f" (SELECT COUNT(*) FROM {table}) > 0)"
        )
    progress("Checking row counts")
    wrong = [
        f"{entry.table}: {entry.source_rows} in SQLite, {found} copied"
        for entry in report.tables
        if (found := _count(tx, entry.table)) != entry.source_rows
    ]
    if wrong:
        raise MigrationError("The row counts differ, nothing was copied. " + "; ".join(wrong))


def _copy_table(origin: sqlite3.Connection, tx: Transaction, table: str) -> None:
    cursor = origin.execute(f'SELECT * FROM "{table}"')
    columns = [column[0] for column in cursor.description]
    known = {
        row["column_name"]
        for row in tx.execute(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_schema = current_schema() AND table_name = ?",
            (table,),
        ).rows
    }
    extra = [column for column in columns if column not in known]
    if extra:
        raise MigrationError(
            f"{table} has columns the PostgreSQL schema doesn't: {', '.join(extra)}. "
            "Upgrade AgentForge and try again."
        )
    names = ", ".join('"' + column + '"' for column in columns)
    marks = ", ".join("?" for _ in columns)
    sql = f'INSERT INTO "{table}" ({names}) VALUES ({marks})'
    while batch := cursor.fetchmany(BATCH_ROWS):
        tx.executemany(sql, batch)


def _count(tx: Transaction, table: str) -> int:
    return int(tx.execute(f"SELECT COUNT(*) AS n FROM {table}").rows[0]["n"])


def _count_sqlite(origin: sqlite3.Connection, table: str) -> int:
    try:
        return int(origin.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    except sqlite3.OperationalError:
        return 0  # A file from an old version lacks the newer tables; they are created empty.


def _describe_target(url: str, report: MigrationReport) -> None:
    """Dry run: look at the target without creating anything."""
    database = PostgresDatabase(url, min_size=1, max_size=1)
    try:
        with database.transaction() as tx:
            for entry in report.tables:
                exists = tx.execute("SELECT to_regclass(?) AS name", (entry.table,)).rows[0]["name"]
                entry.target_rows = _count(tx, entry.table) if exists else None
    finally:
        database.close()
    wanted = {entry.table: entry.source_rows for entry in report.tables}
    held = {entry.table: entry.target_rows or 0 for entry in report.tables}
    if not any(held.values()):
        report.notes.append("The target is empty: the copy would go ahead.")
    elif held == wanted:
        report.notes.append("The target already holds this data: nothing to do.")
    else:
        report.notes.append(
            "The target already has other data: the copy would be refused. "
            "Use an empty database."
        )
