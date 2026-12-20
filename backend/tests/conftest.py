from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.storage import PostgresStorage, SqliteStorage


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        default_workspace=tmp_path / "workspace",
        allowed_hosts=("testserver",),
        # Off so tests can read the last model request; tests/test_memory.py turns it on.
        memory_extract=False,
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


@pytest.fixture(autouse=True)
def storage_backend(request: pytest.FixtureRequest) -> Iterator[None]:
    """With AGENTFORGE_TEST_BACKEND=postgres, every `Storage(path)` is PostgreSQL instead.

    Each distinct path gets its own schema, so reopening a path sees the same data and two
    paths stay separate, as with files. Tests marked `sqlite_only` need the real SQLite file.
    """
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

    def open_postgres(cls: type, path: object = ":memory:", *args: object, **kwargs: object) -> Any:
        key = str(path) if str(path) != ":memory:" else f":memory:{len(opened)}"
        if key not in urls:
            schemas[key], urls[key] = _create_schema(base)
        storage = PostgresStorage(urls[key])
        opened.append(storage)
        return storage

    # Not monkeypatch: the class has no __new__ of its own, and putting object.__new__ back
    # (which is what monkeypatch would do) breaks SqliteStorage(path) in every later test.
    SqliteStorage.__new__ = staticmethod(open_postgres)  # type: ignore[method-assign,assignment]
    try:
        yield
    finally:
        del SqliteStorage.__new__
        for storage in opened:
            storage.close()
        for schema in schemas.values():
            _drop_schema(base, schema)
