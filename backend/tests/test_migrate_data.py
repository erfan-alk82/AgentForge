"""Copying a SQLite database into PostgreSQL (#67)."""

from __future__ import annotations

import re
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from agentforge import __main__ as cli
from agentforge import migrate_data, schema
from agentforge.database import DatabaseUnavailableError, SqliteDatabase, Transaction
from agentforge.db_config import DatabaseConfigError
from agentforge.memory.models import (
    EdgeKind,
    MemoryEdge,
    MemoryItem,
    MemoryKind,
    MemorySource,
    SourceType,
)
from agentforge.migrate_data import MigrationError, migrate_to_postgres
from agentforge.models import (
    ChatMessageRecord,
    ChatRecord,
    ProviderKind,
    ProviderRecord,
    RunRecord,
    RunStatus,
    SkillRecord,
    WorkspaceRecord,
)
from agentforge.storage import PostgresStorage, SqliteStorage

pytestmark = pytest.mark.sqlite_only

URL = "postgresql://agentforge:pw@localhost:5432/agentforge"


def _at(minute: int) -> datetime:
    return datetime(2026, 1, 1, 12, 0, 0).astimezone() + timedelta(minutes=minute)


def _backups(path: Path) -> list[Path]:
    return sorted((path.parent / "backups").glob("*.db"))


def test_every_table_is_in_the_list_of_tables_to_copy() -> None:
    created = set(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", schema.TABLES))

    assert set(schema.DATA_TABLES) == created
    assert len(set(schema.DATA_TABLES)) == len(schema.DATA_TABLES)
    assert set(schema.IDENTITY_TABLES) <= created


def test_executemany_inserts_every_row(tmp_path: Path) -> None:
    SqliteStorage(tmp_path / "a.db").close()
    db = SqliteDatabase(tmp_path / "a.db")
    try:
        with db.transaction() as tx:
            tx.executemany("INSERT INTO app_settings VALUES (?, ?)", [("a", "1"), ("b", "2")])
        rows = db.query("SELECT key FROM app_settings ORDER BY key")
    finally:
        db.close()

    assert [row["key"] for row in rows] == ["a", "b"]


def test_a_missing_source_is_reported(tmp_path: Path) -> None:
    with pytest.raises(MigrationError, match="no SQLite database"):
        migrate_to_postgres(tmp_path / "missing.db", URL)


def test_a_bad_target_is_refused_before_anything_changes(tmp_path: Path) -> None:
    source = tmp_path / "a.db"
    SqliteStorage(source).close()
    before = source.read_bytes()

    with pytest.raises(DatabaseConfigError):
        migrate_to_postgres(source, "mysql://x/y")

    assert source.read_bytes() == before and _backups(source) == []


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_missing_driver_is_reported_before_anything_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dry_run: bool
) -> None:
    source = tmp_path / "a.db"
    SqliteStorage(source).close()
    before = source.read_bytes()
    monkeypatch.setitem(sys.modules, "psycopg", None)

    with pytest.raises(DatabaseUnavailableError, match="psycopg"):
        migrate_to_postgres(source, URL, dry_run=dry_run)

    assert source.read_bytes() == before and _backups(source) == []


def test_the_command_needs_the_target_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENTFORGE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("AGENTFORGE_DATABASE_URL", raising=False)

    assert cli.main(["migrate-to-postgres"]) == 1

    assert "AGENTFORGE_DATABASE_URL" in capsys.readouterr().err


# -- PostgreSQL (needs AGENTFORGE_TEST_DATABASE_URL, see conftest.py) --------------------------


async def _populate(path: Path) -> int:
    """Some of everything. Returns how many rows that makes."""
    storage = SqliteStorage(path)
    try:
        await storage.add_provider(
            ProviderRecord(
                id="p1",
                name="Local",
                kind=ProviderKind.OPENAI_COMPATIBLE,
                base_url="http://localhost:11434/v1",
                model="m",
                api_key="not-a-real-key",
                created_at=_at(0),
            )
        )
        await storage.add_provider_usage("p1", "2026-01-01", 10, 5, 0.25)
        await storage.add_run(
            RunRecord(
                id="r1",
                task="do it",
                provider_id="p1",
                workspace="/ws",
                status=RunStatus.COMPLETED,
                created_at=_at(0),
                updated_at=_at(1),
            )
        )
        await storage.add_event("r1", "run.started", {"a": 1})
        await storage.add_event("r1", "run.finished", {"b": [1, 2]})
        await storage.set_setting("theme", {"dark": True})
        skill = SkillRecord(
            id="s1", name="s", description="d", body="b", source="custom", installed_at=_at(0)
        )
        await storage.save_skill(skill)
        for _ in range(3):
            await storage.add_skill_version(skill, keep=10)
        await storage.save_chat(
            ChatRecord(id="c1", title="t", provider_id="p1", created_at=_at(0), updated_at=_at(0))
        )
        await storage.add_chat_message(
            ChatMessageRecord(id="m1", chat_id="c1", role="user", content="hi", created_at=_at(0))
        )
        await storage.add_workspace(
            WorkspaceRecord(id="w1", name="w", path="/ws", created_at=_at(0))
        )
        source = MemorySource(type=SourceType.USER)
        for minute, item_id in enumerate(("i1", "i2")):
            item = MemoryItem(
                id=item_id,
                workspace="/ws",
                kind=MemoryKind.FACT,
                title=item_id,
                source=source,
                confidence=0.5,
                created_at=_at(minute),
                updated_at=_at(minute),
            )
            await storage.save_memory_item(item, actor="u", action="created", at=_at(minute))
        edge = MemoryEdge(
            id="e1",
            workspace="/ws",
            src="i1",
            dst="i2",
            kind=EdgeKind.RELATES_TO,
            source=source,
            created_at=_at(0),
        )
        await storage.add_memory_edge(edge)
        announced = len(await storage.list_project_events("default", 0))
    finally:
        storage.close()
    # provider, usage, run, 2 events, setting, skill, 3 versions, chat, message, workspace,
    # 2 memory items, 2 history rows, 1 edge, and the project events those changes announced
    return 1 + 1 + 1 + 2 + 1 + 1 + 3 + 1 + 1 + 1 + 2 + 2 + 1 + announced


@pytest.mark.anyio
async def test_a_populated_database_arrives_complete(tmp_path: Path, pg_schema_url: str) -> None:
    source = tmp_path / "agentforge.db"
    expected = await _populate(source)

    report = migrate_to_postgres(source, pg_schema_url)

    copied = PostgresStorage(pg_schema_url)
    try:
        assert report.total_rows == expected and not report.already_done
        assert report.backup is not None and report.backup.is_file()
        assert [p.id for p in await copied.list_providers()] == ["p1"]
        assert [e.seq for e in await copied.list_events("r1")] == [1, 2]
        assert await copied.get_setting("theme") == {"dark": True}
        assert [c.content for c in await copied.list_chat_messages("c1")] == ["hi"]
        assert [i.id for i in await copied.list_memory_items("/ws")] == ["i2", "i1"]
        assert len(await copied.memory_history("i1")) == 1
        assert [e.id for e in await copied.list_memory_edges("/ws")] == ["e1"]
        versions = await copied.list_skill_versions("s1")
        skill = versions[0][2]
        # Numbering continues after the copied rows instead of starting again at 1.
        await copied.add_skill_version(skill, keep=10)
        newest = (await copied.list_skill_versions("s1"))[0][0]
        assert newest > max(version[0] for version in versions)
    finally:
        copied.close()


@pytest.mark.anyio
async def test_running_it_again_changes_nothing_and_other_data_is_refused(
    tmp_path: Path, pg_schema_url: str
) -> None:
    source = tmp_path / "agentforge.db"
    await _populate(source)
    migrate_to_postgres(source, pg_schema_url)

    again = migrate_to_postgres(source, pg_schema_url)
    assert again.already_done

    other = SqliteStorage(tmp_path / "other.db")
    await other.set_setting("extra", 1)
    other.close()
    with pytest.raises(MigrationError, match="already has data"):
        migrate_to_postgres(tmp_path / "other.db", pg_schema_url)


@pytest.mark.anyio
async def test_a_dry_run_reports_and_changes_nothing(tmp_path: Path, pg_schema_url: str) -> None:
    import psycopg

    source = tmp_path / "agentforge.db"
    expected = await _populate(source)
    before = source.read_bytes()

    report = migrate_to_postgres(source, pg_schema_url, dry_run=True)

    with psycopg.connect(pg_schema_url) as conn:
        created = conn.execute("SELECT to_regclass('providers')").fetchone()[0]
    assert report.dry_run and report.total_rows == expected
    assert any("empty" in note for note in report.notes)
    assert created is None
    assert source.read_bytes() == before and _backups(source) == []


@pytest.mark.anyio
async def test_a_failed_copy_leaves_the_target_empty_so_it_can_run_again(
    tmp_path: Path, pg_schema_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "agentforge.db"
    expected = await _populate(source)
    real_copy = migrate_data._copy_table
    copied: list[str] = []

    def copy_then_fail(origin: sqlite3.Connection, tx: Transaction, table: str) -> None:
        if len(copied) == 4:
            raise RuntimeError("connection lost")
        real_copy(origin, tx, table)
        copied.append(table)

    monkeypatch.setattr(migrate_data, "_copy_table", copy_then_fail)
    with pytest.raises(RuntimeError, match="connection lost"):
        migrate_to_postgres(source, pg_schema_url)
    monkeypatch.undo()

    report = migrate_to_postgres(source, pg_schema_url)

    assert copied == list(schema.DATA_TABLES[:4])
    assert report.total_rows == expected and not report.already_done
