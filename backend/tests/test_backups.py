"""Scheduled backups (#27, ADR 0040)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge import db_upgrade
from agentforge.config import Settings
from agentforge.projects import required_role

# Backups copy the SQLite file itself.
pytestmark = pytest.mark.sqlite_only


def _service(client: TestClient) -> Any:
    return client.app.state.services.backups  # type: ignore[attr-defined]


def test_only_admins_reach_backups() -> None:
    for method in ("GET", "PUT", "POST"):
        assert required_role(method, "/api/v1/backups") == "admin"


def test_backups_are_off_until_asked_for(client: TestClient, settings: Settings) -> None:
    state = client.get("/api/v1/backups").json()

    assert state["supported"] and state["schedule"] == {"every_hours": None, "keep": 7}
    assert client.portal is not None
    client.portal.call(_service(client).run_if_due)
    assert not (settings.data_dir / "backups").exists()


def test_back_up_now_keeps_only_its_own_newest(client: TestClient, settings: Settings) -> None:
    folder = settings.data_dir / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    others = [
        "before-upgrade-v1-20200101-000000-000000.db",
        "manual-20200101-000000-000000.db",
        "scheduled-notes.db",
    ]
    for name in others:
        (folder / name).write_text("keep me")
    client.put("/api/v1/backups", json={"every_hours": None, "keep": 2})

    made = []
    for _ in range(3):
        response = client.post("/api/v1/backups")
        assert response.status_code == 200, response.text
        made.append(response.json()["last"]["file"])

    assert sorted(path.name for path in folder.iterdir()) == sorted(others + made[1:])
    assert response.json()["last"]["ok"] is True
    with closing(sqlite3.connect(folder / made[-1])) as copy:
        assert copy.execute("SELECT COUNT(*) FROM agents").fetchone()[0] == 3


def test_the_schedule_backs_up_when_due(client: TestClient, settings: Settings) -> None:
    client.put("/api/v1/backups", json={"every_hours": 24, "keep": 3})
    assert client.portal is not None

    client.portal.call(_service(client).run_if_due)
    client.portal.call(_service(client).run_if_due)

    assert len(list((settings.data_dir / "backups").glob("scheduled-*.db"))) == 1


def test_a_failed_backup_is_reported(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(db_path: Path, keep: int) -> Path:
        raise OSError("No space left on device")

    monkeypatch.setattr(db_upgrade, "scheduled_backup", full)

    response = client.post("/api/v1/backups")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "backup_failed"
    last = client.get("/api/v1/backups").json()["last"]
    assert last["ok"] is False and "No space left" in last["error"]


def test_a_broken_copy_leaves_no_file(tmp_path: Path) -> None:
    broken = tmp_path / "agentforge.db"
    broken.write_bytes(b"not a database at all" * 100)

    with pytest.raises(sqlite3.DatabaseError):
        db_upgrade.backup(broken)

    assert list((tmp_path / "backups").iterdir()) == []


def test_postgresql_is_not_backed_up(client: TestClient, settings: Settings) -> None:
    service = _service(client)
    service._settings = replace(settings, database_url="postgresql://db.example.com/agentforge")

    state = client.get("/api/v1/backups").json()

    assert not state["supported"] and "pg_dump" in state["reason"]
    assert client.post("/api/v1/backups").json()["error"]["code"] == "backup_unsupported"
    assert client.put("/api/v1/backups", json={"every_hours": 1}).status_code == 400
