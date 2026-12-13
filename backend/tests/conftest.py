from __future__ import annotations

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
