from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.storage import PostgresStorage, SqliteStorage


@pytest.fixture(autouse=True)
def secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """One key for every storage a test opens; tests/test_secrets.py covers where keys live."""
    monkeypatch.setenv("AGENTFORGE_SECRET_KEY", "test-only-" + "k" * 32)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        default_workspace=tmp_path / "workspace",
        allowed_hosts=("testserver",),
        # Off so tests can read the last model request; tests/test_memory.py turns it on.
        memory_extract=False,
        # Route tests call the API directly; tests/test_auth.py covers authentication.
        auth_mode="off",
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client


# -- PostgreSQL ----------------------------------------------------------------------------
# Tests that need a server run when this points at an empty-enough database, for example
# postgresql://agentforge:agentforge@localhost:5432/agentforge_test. Each test gets its own
# schema inside it and the schema is dropped afterwards, so tests can't see each other.
PG_URL_ENV = "AGENTFORGE_TEST_DATABASE_URL"
# `postgres` runs the whole suite on PostgreSQL (CI does). Anything else keeps SQLite.
BACKEND_ENV = "AGENTFORGE_TEST_BACKEND"


def _create_schema(base: str) -> tuple[str, str]:
    """A new empty schema in the test database, and a URL that uses only that schema."""
    import psycopg

    schema = f"t_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
    separator = "&" if "?" in base else "?"
    return schema, f"{base}{separator}options=-csearch_path%3D{schema}"


def _drop_schema(base: str, schema: str) -> None:
    import psycopg

    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def pg_schema_url() -> Iterator[str]:
    base = os.environ.get(PG_URL_ENV)
    if not base:
        pytest.skip(f"set {PG_URL_ENV} to run against PostgreSQL")
    pytest.importorskip("psycopg")
    schema, url = _create_schema(base)
    try:
        yield url
    finally:
        _drop_schema(base, schema)


# Set while a test runs on PostgreSQL: how `Storage(path)` finds the schema for a path.
_postgres_opener: Callable[[object], PostgresStorage] | None = None


def _sqlite_storage_new(cls: type, *args: object, **kwargs: object) -> Any:
    """Installed once on SqliteStorage: PostgreSQL while a test asks for it, else normal.

    It stays installed for the whole run. Removing a `__new__` again (del or monkeypatch)
    leaves the class unable to take constructor arguments (object.__new__ then raises).
    """
    if _postgres_opener is not None:
        return _postgres_opener(args[0] if args else kwargs.get("path", ":memory:"))
    return object.__new__(cls)


SqliteStorage.__new__ = staticmethod(_sqlite_storage_new)  # type: ignore[method-assign,assignment]


@pytest.fixture(autouse=True)
def storage_backend(request: pytest.FixtureRequest) -> Iterator[None]:
    """With AGENTFORGE_TEST_BACKEND=postgres, every `Storage(path)` is PostgreSQL instead.

    Each distinct path gets its own schema, so reopening a path sees the same data and two
    paths stay separate, as with files. Tests marked `sqlite_only` need the real SQLite file.
    """
    global _postgres_opener
    wanted = os.environ.get(BACKEND_ENV, "sqlite") == "postgres"
    if not wanted or request.node.get_closest_marker("sqlite_only"):
        yield
        return
    base = os.environ.get(PG_URL_ENV)
    if not base:
        pytest.fail(f"{BACKEND_ENV}=postgres needs {PG_URL_ENV}")
    schemas: dict[str, str] = {}
    urls: dict[str, str] = {}
    opened: list[PostgresStorage] = []

    def open_postgres(path: object) -> PostgresStorage:
        if str(path) != ":memory:":
            # SQLite creates the folder of its file; code that looks at the data dir expects it.
            Path(str(path)).parent.mkdir(parents=True, exist_ok=True)
        key = str(path) if str(path) != ":memory:" else f":memory:{len(opened)}"
        if key not in urls:
            schemas[key], urls[key] = _create_schema(base)
        storage = PostgresStorage(urls[key])
        opened.append(storage)
        return storage

    _postgres_opener = open_postgres
    try:
        yield
    finally:
        _postgres_opener = None
        for storage in opened:
            storage.close()
        for schema in schemas.values():
            _drop_schema(base, schema)
