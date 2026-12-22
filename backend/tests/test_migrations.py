"""Versioned migrations: a fresh database and an upgraded one end with the same schema (#64)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from agentforge import db_upgrade, migrations, schema
from agentforge.database import SqliteDatabase, Transaction, translate_placeholders, upsert
from agentforge.storage import PostgresStorage, SqliteStorage

pytestmark = pytest.mark.sqlite_only

TableShape = dict[str, set[tuple[str, str, int, str | None]]]


def _shape(path: Path) -> TableShape:
    """Every table's columns as (name, type, not null, default), ignoring column order."""
    shape: TableShape = {}
    with closing(sqlite3.connect(path)) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for table in tables:
            columns = conn.execute(f"PRAGMA table_info({table})")
            shape[table] = {(row[1], row[2], row[3], row[4]) for row in columns}
    return shape


def _applied(path: Path) -> list[tuple[int, str]]:
    with closing(sqlite3.connect(path)) as conn:
        return list(conn.execute("SELECT version, name FROM schema_migrations ORDER BY version"))


def test_a_new_database_records_the_baseline_migration(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    SqliteStorage(path).close()

    assert _applied(path) == [(m.version, m.name) for m in migrations.MIGRATIONS]
    assert _applied(path)[0] == (1, "baseline schema")
    assert migrations.LATEST_VERSION == db_upgrade.SCHEMA_VERSION


def test_opening_again_applies_nothing(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    SqliteStorage(path).close()
    db = SqliteDatabase(path)
    try:
        assert migrations.migrate(db) == []
    finally:
        db.close()


def test_an_upgraded_database_has_the_same_schema_as_a_new_one(tmp_path: Path) -> None:
    fresh = tmp_path / "fresh.db"
    SqliteStorage(fresh).close()

    # A database from before those columns existed: take them away again.
    old = tmp_path / "old.db"
    SqliteStorage(old).close()
    with closing(sqlite3.connect(old)) as conn, conn:
        for table, column, _ in schema.COLUMN_MIGRATIONS:
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.execute("DROP TABLE schema_migrations")
        conn.execute("PRAGMA user_version = 0")
    assert _shape(old) != _shape(fresh)

    SqliteStorage(old).close()

    assert _shape(old) == _shape(fresh)
    assert [version for version, _ in _applied(old)] == list(
        range(1, migrations.LATEST_VERSION + 1)
    )


def test_a_database_with_a_newer_migration_is_refused(tmp_path: Path) -> None:
    db = SqliteDatabase(tmp_path / "a.db")
    try:
        migrations.migrate(db)
        db.query(
            "INSERT INTO schema_migrations VALUES (?, ?, ?)", (999, "from the future", "2099-01-01")
        )
        with pytest.raises(db_upgrade.DatabaseTooNewError, match="newer AgentForge"):
            migrations.migrate(db)
    finally:
        db.close()


def test_new_migrations_run_once_and_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[tuple[int, str]] = []

    def step(number: int) -> migrations.Migration:
        def apply(tx: Transaction, dialect: str) -> None:
            ran.append((number, dialect))

        return migrations.Migration(number, f"step {number}", apply)

    db = SqliteDatabase(tmp_path / "a.db")
    try:
        migrations.migrate(db)
        after = migrations.LATEST_VERSION
        added = (step(after + 1), step(after + 2))
        monkeypatch.setattr(migrations, "MIGRATIONS", (*migrations.MIGRATIONS, *added))
        monkeypatch.setattr(migrations, "LATEST_VERSION", after + 2)

        first = migrations.migrate(db)
        second = migrations.migrate(db)
    finally:
        db.close()

    assert [m.version for m in first] == [after + 1, after + 2]
    assert second == []
    assert ran == [(after + 1, "sqlite"), (after + 2, "sqlite")]


def test_a_failing_migration_leaves_no_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(tx: Transaction, dialect: str) -> None:
        raise RuntimeError("boom")

    db = SqliteDatabase(tmp_path / "a.db")
    try:
        migrations.migrate(db)
        applied = list(range(1, migrations.LATEST_VERSION + 1))
        bad = migrations.Migration(applied[-1] + 1, "broken", broken)
        monkeypatch.setattr(migrations, "MIGRATIONS", (*migrations.MIGRATIONS, bad))
        monkeypatch.setattr(migrations, "LATEST_VERSION", bad.version)
        with pytest.raises(RuntimeError, match="boom"):
            migrations.migrate(db)
        versions = [row["version"] for row in db.query("SELECT version FROM schema_migrations")]
    finally:
        db.close()

    assert sorted(versions) == applied


def test_placeholders_become_psycopg_markers_outside_quotes() -> None:
    sql = "SELECT * FROM t WHERE a = ? AND note = 'is it?' AND b LIKE '50%' AND c LIKE ?"

    assert translate_placeholders(sql) == (
        "SELECT * FROM t WHERE a = %s AND note = 'is it?' AND b LIKE '50%%' AND c LIKE %s"
    )
    assert translate_placeholders("SELECT 5 % 2, ?") == "SELECT 5 %% 2, %s"


def test_upsert_updates_every_column_except_the_key() -> None:
    sql, params = upsert("app_settings", {"key": "k", "value": "v"}, ("key",))

    assert sql == (
        "INSERT INTO app_settings (key, value) VALUES (?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value"
    )
    assert params == ("k", "v")


def test_the_schema_has_no_spelling_only_one_database_accepts() -> None:
    for dialect in ("sqlite", "postgresql"):
        text = "\n".join(schema.statements(dialect))
        assert "@" not in text
    sqlite_text = "\n".join(schema.statements("sqlite"))
    postgres_text = "\n".join(schema.statements("postgresql"))
    assert "AUTOINCREMENT" in sqlite_text and "AUTOINCREMENT" not in postgres_text
    assert "GENERATED BY DEFAULT AS IDENTITY" in postgres_text
    assert "DOUBLE PRECISION" in postgres_text and "REAL" not in postgres_text


# -- PostgreSQL (needs AGENTFORGE_TEST_DATABASE_URL, see conftest.py) --------------------------


def _pg_columns(url: str) -> dict[str, set[tuple[str, str, str, str | None]]]:
    import psycopg

    with psycopg.connect(url) as conn:
        rows = conn.execute(
            "SELECT table_name, column_name, data_type, is_nullable, column_default"
            " FROM information_schema.columns WHERE table_schema = current_schema()"
        ).fetchall()
    shape: dict[str, set[tuple[str, str, str, str | None]]] = {}
    for table, column, kind, nullable, default in rows:
        shape.setdefault(table, set()).add((column, kind, nullable, default))
    return shape


def test_postgres_fresh_and_upgraded_schemas_match(pg_schema_url: str) -> None:
    import psycopg

    PostgresStorage(pg_schema_url).close()
    fresh = _pg_columns(pg_schema_url)

    with psycopg.connect(pg_schema_url, autocommit=True) as conn:
        for table, column, _ in schema.COLUMN_MIGRATIONS:
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.execute("DROP TABLE schema_migrations")
    assert _pg_columns(pg_schema_url) != fresh

    PostgresStorage(pg_schema_url).close()

    assert _pg_columns(pg_schema_url) == fresh
