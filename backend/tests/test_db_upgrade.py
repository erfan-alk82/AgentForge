"""Database upgrades (#22): backup before migrating, refuse newer files, restore."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from agentforge import __main__ as cli
from agentforge import db_upgrade
from agentforge.storage import Storage

pytestmark = pytest.mark.sqlite_only


def _open_and_close(path: Path) -> None:
    Storage(path).close()


def _backups(path: Path) -> list[Path]:
    return sorted((path.parent / "backups").glob("*.db"))


def _old_database(path: Path) -> None:
    """A database from before schema versions existed, with one row of user data."""
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("""INSERT INTO app_settings VALUES ('keep', '"me"')""")


def _value(path: Path) -> str | None:
    with closing(sqlite3.connect(path)) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key='keep'").fetchone()
    return row[0] if row else None


def test_a_new_database_gets_the_version_and_no_backup(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    _open_and_close(path)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db_upgrade.SCHEMA_VERSION
    assert _backups(path) == []


def test_an_older_database_is_backed_up_once_before_migrating(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    _old_database(path)
    _open_and_close(path)
    [backup] = _backups(path)
    assert backup.name.startswith("before-upgrade-v0-")
    assert _value(backup) == '"me"'
    with closing(sqlite3.connect(backup)) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {"app_settings"}  # taken before the new tables were created
    _open_and_close(path)
    assert _backups(path) == [backup]


def test_a_database_from_a_newer_version_is_refused_untouched(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    _old_database(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("PRAGMA user_version = 999")
    before = path.read_bytes()
    with pytest.raises(db_upgrade.DatabaseTooNewError, match="newer AgentForge"):
        Storage(path)
    assert path.read_bytes() == before


def test_only_the_newest_automatic_backups_are_kept(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    _old_database(path)
    manual = db_upgrade.backup(path)
    for _ in range(db_upgrade.KEEP_AUTOMATIC + 3):
        with closing(sqlite3.connect(path)) as conn:
            db_upgrade.prepare(conn, str(path), [])
    automatic = [p for p in _backups(path) if p.name.startswith("before-upgrade-")]
    assert len(automatic) == db_upgrade.KEEP_AUTOMATIC
    assert manual.exists()


def test_restore_replaces_the_database_and_keeps_the_replaced_one(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    _old_database(path)
    good = db_upgrade.backup(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""UPDATE app_settings SET value='"broken"'""")
    saved = db_upgrade.restore(path, good)
    assert _value(path) == '"me"'
    assert saved is not None and _value(saved) == '"broken"'


def test_restore_refuses_a_file_that_is_not_a_database(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    _old_database(path)
    junk = tmp_path / "junk.db"
    junk.write_text("not sqlite", encoding="utf-8")
    with pytest.raises(ValueError, match="not a usable"):
        db_upgrade.restore(path, junk)
    assert _value(path) == '"me"'


def test_cli_backup_and_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENTFORGE_DATA_DIR", str(tmp_path))
    path = tmp_path / "agentforge.db"
    _old_database(path)
    assert cli.main(["backup"]) == 0
    [made] = _backups(path)
    assert str(made) in capsys.readouterr().out
    assert cli.main(["restore", str(made)]) == 0
    assert cli.main(["restore", str(tmp_path / "missing.db")]) == 1
