"""The database connection setting (#65): validation, TLS default, secrecy, doctor."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentforge import __main__ as cli
from agentforge.config import Settings
from agentforge.db_config import (
    DatabaseConfigError,
    check_database,
    parse_database_url,
    redact_url,
)
from agentforge.migrations import LATEST_VERSION
from agentforge.storage import PostgresStorage, SqliteStorage, open_storage

pytestmark = pytest.mark.sqlite_only

SECRET = "s3cret-pw"


def test_a_remote_server_gets_tls_unless_the_url_says_otherwise() -> None:
    target = parse_database_url(f"postgresql://app:{SECRET}@db.example.com:6543/agentforge")

    assert (target.host, target.port, target.database, target.user) == (
        "db.example.com",
        6543,
        "agentforge",
        "app",
    )
    assert target.sslmode == "require" and not target.local
    assert target.url.endswith("/agentforge?sslmode=require")


def test_the_tls_default_extends_an_existing_query() -> None:
    target = parse_database_url("postgresql://app:pw@db.example.com/agentforge?application_name=af")

    assert target.url.endswith("?application_name=af&sslmode=require")


def test_an_explicit_sslmode_is_kept(caplog: pytest.LogCaptureFixture) -> None:
    strict = parse_database_url("postgresql://a:b@db.example.com/x?sslmode=verify-full")
    assert strict.sslmode == "verify-full" and strict.url.count("sslmode") == 1

    with caplog.at_level(logging.WARNING):
        plain = parse_database_url("postgresql://a:b@db.example.com/x?sslmode=disable")
    assert plain.sslmode == "disable" and not plain.encrypted_by_policy
    assert "not required to use TLS" in caplog.text


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_this_machine_is_left_to_the_driver_default(host: str) -> None:
    target = parse_database_url(f"postgres://app:pw@{host}/agentforge")

    assert target.local and target.port == 5432
    assert target.url == f"postgres://app:pw@{host}/agentforge"


def test_a_unix_socket_counts_as_this_machine() -> None:
    target = parse_database_url("postgresql://app@/agentforge?host=/var/run/postgresql")

    assert target.local and target.host == "/var/run/postgresql"


@pytest.mark.parametrize(
    ("url", "hint"),
    [
        (f"mysql://app:{SECRET}@db/agentforge", "PostgreSQL URL"),
        (f"app:{SECRET}@db/agentforge", "PostgreSQL URL"),
        (f"postgresql:///agentforge?password={SECRET}", "no host"),
        (f"postgresql://app:{SECRET}@db:notaport/agentforge", "port"),
        (f"postgresql://app:{SECRET}@db.example.com/", "no database name"),
        (f"postgresql://app:{SECRET}@db.example.com/x?sslmode=sometimes", "sslmode"),
    ],
)
def test_a_bad_url_gets_an_actionable_message_without_the_password(url: str, hint: str) -> None:
    with pytest.raises(DatabaseConfigError) as caught:
        parse_database_url(url)

    assert hint in str(caught.value)
    assert SECRET not in str(caught.value)


def test_redact_url_hides_the_password_only() -> None:
    shown = redact_url(f"postgresql://app:{SECRET}@db.example.com:5432/x?sslmode=require")

    assert shown == "postgresql://app:***@db.example.com:5432/x?sslmode=require"
    assert redact_url("postgresql://app@db/x") == "postgresql://app@db/x"
    assert SECRET not in redact_url(f"postgresql://app@db/x?password={SECRET}")


def test_the_setting_is_read_from_the_environment_and_kept_out_of_repr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENTFORGE_DATABASE_URL", f"  postgresql://app:{SECRET}@db/x  ")

    settings = Settings.from_env()

    assert settings.database_url == f"postgresql://app:{SECRET}@db/x"
    assert SECRET not in repr(settings)


def test_without_a_url_the_embedded_file_is_used(tmp_path: Path) -> None:
    storage = open_storage(Settings(data_dir=tmp_path))
    try:
        assert isinstance(storage, SqliteStorage)
    finally:
        storage.close()
    assert (tmp_path / "agentforge.db").is_file()


def test_a_bad_url_stops_startup_before_anything_is_created(tmp_path: Path) -> None:
    with pytest.raises(DatabaseConfigError):
        open_storage(Settings(data_dir=tmp_path, database_url="mysql://x/y"))

    assert not (tmp_path / "agentforge.db").exists()


def test_status_names_the_backend_but_not_the_url(client: TestClient) -> None:
    body = client.get("/api/v1/status").json()

    assert body["database"] == "sqlite"
    assert "url" not in " ".join(body).lower()


def test_check_reports_the_sqlite_file(tmp_path: Path) -> None:
    result = check_database(Settings(data_dir=tmp_path / "new"))

    assert result.ok and "will be created" in result.summary


def test_check_says_when_the_postgresql_driver_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "psycopg", None)
    url = f"postgresql://app:{SECRET}@db.example.com/agentforge"

    result = check_database(Settings(data_dir=tmp_path, database_url=url))

    assert not result.ok
    assert "psycopg" in result.summary and "pip install" in result.summary
    assert SECRET not in result.summary


def test_check_reports_a_bad_url(tmp_path: Path) -> None:
    result = check_database(Settings(data_dir=tmp_path, database_url=f"mysql://a:{SECRET}@h/d"))

    assert not result.ok and "PostgreSQL URL" in result.summary
    assert SECRET not in result.summary


def test_doctor_prints_one_line_per_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENTFORGE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("AGENTFORGE_DATABASE_URL", raising=False)

    assert cli.main(["doctor"]) == 0

    shown = capsys.readouterr().out
    assert "[ok] Database: SQLite file" in shown
    assert "[--] Command sandbox: none." in shown


def test_doctor_fails_on_a_bad_url_without_printing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENTFORGE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AGENTFORGE_DATABASE_URL", f"mysql://a:{SECRET}@h/d")

    assert cli.main(["doctor"]) == 1

    shown = capsys.readouterr()
    assert "[FAIL] Database" in shown.out
    assert SECRET not in shown.out + shown.err


def test_backup_and_restore_refuse_to_touch_the_wrong_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENTFORGE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AGENTFORGE_DATABASE_URL", "postgresql://a:b@db.example.com/d")

    assert cli.main(["backup"]) == 1
    assert cli.main(["restore", str(tmp_path / "x.db")]) == 1

    assert "pg_dump" in capsys.readouterr().err


# -- PostgreSQL (needs AGENTFORGE_TEST_DATABASE_URL, see conftest.py) --------------------------


def test_postgres_check_and_open_storage(tmp_path: Path, pg_schema_url: str) -> None:
    settings = Settings(data_dir=tmp_path, database_url=pg_schema_url)

    before = check_database(settings)
    storage = open_storage(settings)
    try:
        assert isinstance(storage, PostgresStorage)
    finally:
        storage.close()
    after = check_database(settings)

    assert before.ok and any("no schema yet" in line for line in before.details)
    up_to_date = f"schema version {LATEST_VERSION} (up to date)"
    assert after.ok and any(up_to_date in line for line in after.details)
    assert not (tmp_path / "agentforge.db").exists()
