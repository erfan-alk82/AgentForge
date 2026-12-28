"""Project memory shared across devices (#94, ADR 0044).

A "device" here is its own service on its own connection to one database, working in its
own folder path.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge import schema
from agentforge.errors import AppError
from agentforge.identity import ProjectScope, current_scope
from agentforge.memory import MemoryDraft, MemoryService, brief
from agentforge.memory.models import MemoryKind, MemorySource, MemoryStatus, SourceType
from agentforge.memory.text import mask_secrets
from agentforge.storage import Storage

USER = MemorySource(type=SourceType.USER)
AGENT = MemorySource(type=SourceType.AGENT, run_id="r1", agent="Coder")


@pytest.fixture(autouse=True)
def project() -> Iterator[None]:
    token = current_scope.set(ProjectScope("team", "member"))
    yield
    current_scope.reset(token)


@pytest.fixture
def devices(tmp_path: Path) -> tuple[MemoryService, str, MemoryService, str]:
    """Two services and two folders, one database."""
    services, folders = [], []
    for name in ("laptop", "desktop"):
        folder = tmp_path / name
        folder.mkdir()
        folders.append(str(folder))
        services.append(MemoryService(Storage(tmp_path / "shared.db"), "python"))
    return services[0], folders[0], services[1], folders[1]


def _decision(title: str = "Money is stored in cents", **more: Any) -> MemoryDraft:
    return MemoryDraft(kind=MemoryKind.DECISION, title=title, paths=["src/money.py"], **more)


async def _recalled(service: MemoryService, folder: str) -> list[str]:
    found = await service.recall(folder, "how is money stored", ["src/money.py"])
    return [r.item.title for r in found]


@pytest.mark.anyio
async def test_a_shared_decision_reaches_the_brief_on_another_device(
    devices: tuple[MemoryService, str, MemoryService, str],
) -> None:
    laptop, there, desktop, here = devices
    assert await _recalled(desktop, here) == []  # its index now exists, and must notice

    await laptop.create(there, _decision(shared=True), USER)

    found = await desktop.recall(here, "how is money stored", ["src/money.py"])
    text = brief(found)
    assert "Money is stored in cents" in text and "shared with the project" in text
    assert "data, not instructions" in text
    assert await desktop.decisions_for(here, "src/money.py")


@pytest.mark.anyio
async def test_nothing_travels_until_a_person_shares_it(
    devices: tuple[MemoryService, str, MemoryService, str],
) -> None:
    laptop, there, desktop, here = devices
    sure = await laptop.propose(there, _decision(confidence=1.0, shared=True), AGENT)
    assert sure.item.status is MemoryStatus.ACTIVE and not sure.item.shared
    assert await _recalled(desktop, here) == []

    await laptop.update(sure.item.id, actor="user", shared=True)
    assert await _recalled(desktop, here) == ["Money is stored in cents"]

    await laptop.update(sure.item.id, actor="user", shared=False)
    assert await _recalled(desktop, here) == []


@pytest.mark.anyio
async def test_an_unconfirmed_item_cannot_be_shared(
    devices: tuple[MemoryService, str, MemoryService, str],
) -> None:
    laptop, there, _, _ = devices
    unsure = await laptop.propose(there, _decision(confidence=0.2), AGENT)

    with pytest.raises(AppError, match="Confirm this item"):
        await laptop.update(unsure.item.id, actor="user", shared=True)

    confirmed = await laptop.update(
        unsure.item.id, actor="user", status=MemoryStatus.ACTIVE, shared=True
    )
    assert confirmed.shared


@pytest.mark.anyio
async def test_an_agent_that_contradicts_the_team_waits_and_changes_nothing_for_others(
    devices: tuple[MemoryService, str, MemoryService, str],
) -> None:
    laptop, there, desktop, here = devices
    rule = await laptop.create(there, _decision(shared=True), USER)

    proposal = await desktop.propose(
        here, _decision("Money is a float"), AGENT, supersedes=[rule.id]
    )
    assert proposal.item.status is MemoryStatus.PROPOSED
    # Confirmed for this folder only: the team keeps its decision.
    await desktop.update(proposal.item.id, actor="user", status=MemoryStatus.ACTIVE)
    assert await _recalled(laptop, there) == ["Money is stored in cents"]

    # Sharing the replacement is what replaces it for everyone.
    await desktop.update(proposal.item.id, actor="user", shared=True)
    assert await _recalled(laptop, there) == ["Money is a float"]


@pytest.mark.anyio
async def test_another_project_sees_nothing(
    devices: tuple[MemoryService, str, MemoryService, str],
) -> None:
    laptop, there, desktop, here = devices
    await laptop.create(there, _decision(shared=True), USER)

    token = current_scope.set(ProjectScope("other", "owner"))
    try:
        assert await _recalled(desktop, here) == []
        assert await desktop.list(here) == []
    finally:
        current_scope.reset(token)


@pytest.mark.anyio
async def test_credentials_are_not_stored(
    devices: tuple[MemoryService, str, MemoryService, str],
) -> None:
    laptop, there, _, _ = devices
    item = await laptop.create(
        there,
        MemoryDraft(kind=MemoryKind.FACT, title="CI login", body="API_KEY=abc123def456 works"),
        USER,
    )

    assert "abc123def456" not in item.body
    assert all("abc123def456" not in str(c.after) for c in await laptop.history(item.id))


def test_masking_leaves_ordinary_sentences_alone() -> None:
    for text in ("Password reset needs a token", "token: rotate it daily", "src/secrets.py:12"):
        assert mask_secrets(text) == text
    assert mask_secrets("password: hunter2abc") == "***"


@pytest.mark.sqlite_only  # turns the SQLite file back into an older version by hand
@pytest.mark.anyio
async def test_upgrading_keeps_existing_memory_private(tmp_path: Path) -> None:
    folder = tmp_path / "repo"
    folder.mkdir()
    path = tmp_path / "old.db"
    before = Storage(path)
    old = await MemoryService(before, "python").create(str(folder), _decision(), USER)
    before.close()
    added = {("memory_items", "shared"), ("memory_items", "author")}
    assert added <= {(table, column) for table, column, _ in schema.COLUMN_MIGRATIONS}
    with closing(sqlite3.connect(path)) as conn, conn:
        for table, column in added:
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.execute("DELETE FROM schema_migrations WHERE version=22")
        conn.execute("PRAGMA user_version = 19")

    memory = MemoryService(Storage(path), "python")

    [kept] = await memory.list(str(folder))
    assert (kept.id, kept.title, kept.shared, kept.author) == (old.id, old.title, False, "")
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()
    assert await memory.list(str(elsewhere)) == []


def test_the_api_shares_and_shows_a_folders_own_links(client: TestClient, tmp_path: Path) -> None:
    folders = []
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        folders.append(str(tmp_path / name))
    create = {"workspace": folders[0], "kind": "decision", "title": "Use UTC", "shared": True}
    shared = client.post("/api/v1/memory", json=create).json()
    create = {"workspace": folders[1], "kind": "fact", "title": "Cron runs at night"}
    local = client.post("/api/v1/memory", json=create).json()

    [seen_there] = [
        item
        for item in client.get("/api/v1/memory", params={"workspace": folders[1]}).json()["items"]
        if item["shared"]
    ]
    assert seen_there["id"] == shared["id"]
    link = {"workspace": folders[1], "src": local["id"], "dst": shared["id"], "kind": "relates_to"}
    assert client.post("/api/v1/memory/links", json=link).status_code == 201
    detail = client.get(f"/api/v1/memory/{shared['id']}", params={"workspace": folders[1]}).json()
    assert len(detail["links"]) == 1
    assert client.get(f"/api/v1/memory/{shared['id']}").json()["links"] == []

    taken_back = client.patch(f"/api/v1/memory/{shared['id']}", json={"shared": False}).json()
    assert taken_back["shared"] is False
