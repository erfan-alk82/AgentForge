from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings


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


@pytest.fixture
def pg_schema_url() -> Iterator[str]:
    base = os.environ.get(PG_URL_ENV)
    if not base:
        pytest.skip(f"set {PG_URL_ENV} to run against PostgreSQL")
    psycopg = pytest.importorskip("psycopg")
    schema = f"t_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
    separator = "&" if "?" in base else "?"
    try:
        yield f"{base}{separator}options=-csearch_path%3D{schema}"
    finally:
        with psycopg.connect(base, autocommit=True) as admin:
            admin.execute(f"DROP SCHEMA {schema} CASCADE")
