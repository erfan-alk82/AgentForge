"""Delete everything (#27, ADR 0040). Every database here is a temporary one."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.erase_plan import (
    INSTALLATION_ERASES,
    INSTALLATION_KEEPS,
    PROJECT_ERASES,
    PROJECT_KEEPS,
)
from agentforge.identity import ProjectScope, current_scope
from agentforge.models import AuditEntry, ProjectRecord, RunRecord, RunStatus, utcnow
from agentforge.schema import DATA_TABLES
from agentforge.storage import SqliteStorage

NOW = "2026-01-01T00:00:00+00:00"


def test_every_table_has_an_erase_decision() -> None:
    erased = {table for table, _ in PROJECT_ERASES}
    assert erased.isdisjoint(PROJECT_KEEPS)
    assert erased | set(PROJECT_KEEPS) == set(DATA_TABLES)
    assert set(INSTALLATION_ERASES).isdisjoint(INSTALLATION_KEEPS)
    assert set(INSTALLATION_ERASES) | set(INSTALLATION_KEEPS) == set(DATA_TABLES)


def _rows(project: str) -> list[tuple[str, dict[str, Any]]]:
    """One row in every table that belongs to `project`, or is shared, for `project`."""
    n = project
    stamps = {"created_at": NOW, "updated_at": NOW}
    suffix = "" if project == "default" else f":{project}"
    owned = {"project_id": project}
    return [
        (
            "providers",
            {"id": n, "name": n, "kind": "k", "base_url": "u", "model": "m", "created_at": NOW},
        ),
        ("provider_usage", {"provider_id": n, "day": "d"}),
        (
            "runs",
            {
                "id": n,
                "task": "t",
                "provider_id": n,
                "workspace": "/w",
                "status": "completed",
                **stamps,
                **owned,
            },
        ),
        ("run_checkpoints", {"run_id": n, "setup": "{}", "updated_at": NOW}),
        ("run_turns", {"run_id": n, "node": "agent", "data": "{}", "updated_at": NOW}),
        ("events", {"run_id": n, "seq": 1, "type": "x", "data": "{}", "created_at": NOW}),
        (
            "approvals",
            {
                "id": n,
                "run_id": n,
                "tool": "t",
                "arguments": "{}",
                "status": "approved",
                "created_at": NOW,
            },
        ),
        ("agents", {"id": n, "name": n, "role": "executor", "created_at": NOW}),
        ("app_settings", {"key": f"permissions{suffix}", "value": "{}"}),
        ("app_settings", {"key": f"skill_suggestions_dismissed:{n}", "value": "[]"}),
        ("app_settings", {"key": f"task_runs:{n}", "value": "{}"}),
        ("app_settings", {"key": f"quick_task:{n}", "value": "{}"}),
        ("app_settings", {"key": f"spec_issue:{n}", "value": "{}"}),
        ("app_settings", {"key": f"step_trees:{n}", "value": "{}"}),
        ("app_settings", {"key": f"acceptance:{n}", "value": "{}"}),
        ("workflows", {"id": n, "name": n, **stamps, **owned}),
        (
            "skills",
            {
                "id": n,
                "name": n,
                "description": "d",
                "body": "b",
                "source": "custom",
                "installed_at": NOW,
            },
        ),
        ("skill_versions", {"skill_id": n, "saved_at": NOW, "data": "{}"}),
        (
            "skill_sources",
            {
                "id": n,
                "name": n,
                "kind": "k",
                "location": "l",
                "ref": "r",
                "path": "p",
                "created_at": NOW,
            },
        ),
        ("chats", {"id": n, "title": "t", "provider_id": n, **stamps, **owned}),
        (
            "chat_messages",
            {"id": n, "chat_id": n, "role": "user", "content": "c", "created_at": NOW},
        ),
        ("mcp_servers", {"id": n, "name": n, "command": "c", **stamps}),
        ("workspaces", {"id": n, "name": n, "path": f"/{n}", "created_at": NOW, **owned}),
        (
            "memory_items",
            {
                "id": n,
                "workspace": "/w",
                "kind": "k",
                "title": "t",
                "source": "{}",
                "confidence": 1.0,
                "status": "active",
                **stamps,
                **owned,
            },
        ),
        (
            "memory_edges",
            {
                "id": n,
                "workspace": "/w",
                "src": n,
                "dst": n,
                "kind": "k",
                "source": "{}",
                "created_at": NOW,
            },
        ),
        ("memory_history", {"item_id": n, "at": NOW, "actor": "a", "action": "created"}),
        ("users", {"id": n, "name": n, "password_hash": "h", "created_at": NOW}),
        ("sessions", {"token_hash": n, "user_id": n, "created_at": NOW, "expires_at": NOW}),
        (
            "projects",
            {"id": project, "name": f"name-{n}", "test_command": "pytest", "created_at": NOW},
        ),
        ("project_members", {"project_id": project, "user_id": n, "role": "owner"}),
        (
            "project_events",
            {"seq": 1, "at": NOW, "actor": "a", "kind": "k", "ref_id": "r", "data": "{}", **owned},
        ),
        (
            "specs",
            {
                "id": n,
                "title": "t",
                "request": "r",
                "workspace": "/w",
                "provider_id": n,
                "status": "ready",
                **stamps,
                **owned,
            },
        ),
        ("tasks", {"id": n, "title": "t", "spec_id": n, "status": "done", **stamps, **owned}),
        (
            "ci_watches",
            {
                "id": n,
                "user_id": "u",
                "task_id": n,
                "repo": "o/r",
                "number": 1,
                "url": "u",
                "branch": "b",
                "head_sha": "s",
                "status": "watching",
                "outcome": "pending",
                "since": NOW,
                "next_check_at": NOW,
                "interval_s": 30,
                **stamps,
                **owned,
            },
        ),
        (
            "routing_records",
            {
                "run_id": n,
                "tier": "t",
                "provider_id": n,
                "worker": 0,
                "provider_name": "p",
                "model": "m",
                "passed": 1,
                "checked": 1,
                "run_completed": 1,
                "created_at": NOW,
                **owned,
            },
        ),
        (
            "deployments",
            {
                "id": n,
                "kind": "deploy",
                "status": "pending",
                "repo": "o/r",
                "sha": "abc1234",
                "workspace": "/w",
                "config_digest": "d",
                **stamps,
                **owned,
            },
        ),
        (
            "audit_log",
            {
                "at": NOW,
                "actor_id": "a",
                "actor": "a",
                "method": "POST",
                "path": "/x",
                "status": 200,
                **owned,
            },
        ),
    ]


def _seed(storage: SqliteStorage) -> None:
    with storage._db.transaction() as tx:
        for project in ("default", "other"):
            for table, values in _rows(project):
                marks = ", ".join("?" for _ in values)
                sql = f"INSERT INTO {table} ({', '.join(values)}) VALUES ({marks})"
                tx.execute(sql, tuple(values.values()))


def _count(storage: SqliteStorage) -> dict[str, int]:
    with storage._db.transaction() as tx:
        return {
            table: tx.execute(f"SELECT COUNT(*) AS n FROM {table}").rows[0]["n"]
            for table in DATA_TABLES
        }


def _audit() -> AuditEntry:
    return AuditEntry(
        at=utcnow(), actor_id="a", actor="a", project_id="default", method="POST",
        path="/api/v1/data/erase", status=200, action="data.erase",
    )  # fmt: skip


def _default() -> ProjectRecord:
    return ProjectRecord(id="default", name="name-default", created_at=utcnow())


@pytest.mark.anyio
async def test_erasing_a_project_leaves_other_projects_alone(tmp_path: Path) -> None:
    storage = SqliteStorage(tmp_path / "erase.db")
    try:
        _seed(storage)
        before = _count(storage)

        counts = await storage.erase_data("default", fresh=_default(), audit=_audit())
        after = _count(storage)

        for table, _ in PROJECT_ERASES:
            expected = 7 if table == "app_settings" else 1
            assert counts[table] == expected, table
            assert after[table] == before[table] - expected, table
        for table in PROJECT_KEEPS:
            assert after[table] == before[table] + (table == "audit_log"), table
        project = await storage.get_project("default")
        assert project is not None and project.test_command == ""
        other = await storage.get_project("other")
        assert other is not None and other.test_command == "pytest"
    finally:
        storage.close()


@pytest.mark.anyio
async def test_erasing_the_installation_keeps_only_accounts_and_the_audit_log(
    tmp_path: Path,
) -> None:
    storage = SqliteStorage(tmp_path / "erase.db")
    try:
        _seed(storage)

        await storage.erase_data(None, fresh=_default(), audit=_audit())
        after = _count(storage)

        left = {table: n for table, n in after.items() if n}
        assert left == {
            "users": 2,
            "sessions": 2,
            "audit_log": 3,
            "projects": 1,
            "project_members": 1,
        }
    finally:
        storage.close()


@pytest.mark.anyio
async def test_a_failed_erase_deletes_nothing(tmp_path: Path) -> None:
    storage = SqliteStorage(tmp_path / "erase.db")
    try:
        _seed(storage)
        before = _count(storage)
        # A second project of the same name can't be saved, so the reset at the end fails.
        clash = ProjectRecord(id="default", name="name-other", created_at=utcnow())

        with pytest.raises(Exception, match="(?i)unique"):
            await storage.erase_data("default", fresh=clash, audit=_audit())

        assert _count(storage) == before
    finally:
        storage.close()


def _add_run(client: TestClient, status: RunStatus) -> None:
    storage = client.app.state.services.storage  # type: ignore[attr-defined]
    assert client.portal is not None
    run = RunRecord(
        id=status.value, task="t", provider_id="p", workspace="/w", status=status,
        created_at=utcnow(), updated_at=utcnow(),
    )  # fmt: skip
    client.portal.call(storage.add_run, run)


def _erase(client: TestClient, confirm: str, scope: str = "project") -> Any:
    return client.post("/api/v1/data/erase", json={"scope": scope, "confirm": confirm})


def test_erasing_needs_the_name_and_no_running_task(client: TestClient) -> None:
    _add_run(client, RunStatus.COMPLETED)
    preview = client.get("/api/v1/data/erase").json()
    assert preview["confirm"] == "Default" and preview["counts"]["runs"] == 1

    assert _erase(client, "default").json()["error"]["code"] == "erase_unconfirmed"
    _add_run(client, RunStatus.RUNNING)
    assert client.get("/api/v1/data/erase").json()["running"] == 1
    refused = _erase(client, "Default")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "erase_busy"
    assert len(client.get("/api/v1/runs").json()) == 2


def test_erasing_is_recorded_and_the_defaults_come_back(client: TestClient) -> None:
    _add_run(client, RunStatus.COMPLETED)
    memory = client.app.state.services.memory  # type: ignore[attr-defined]
    memory._indexes["/w"] = object()  # something recall had indexed

    response = _erase(client, "AgentForge", "installation")

    assert response.status_code == 200, response.text
    assert "/w" not in memory._indexes
    assert client.get("/api/v1/runs").json() == []
    assert len(client.get("/api/v1/agents").json()) == 3
    assert len(client.get("/api/v1/workflows").json()) == 1
    assert len(client.get("/api/v1/workspaces").json()) == 1
    entries = client.get("/api/v1/audit", params={"actions_only": True}).json()
    assert [(e["action"], e["detail"]) for e in entries] == [
        ("data.erase", "the whole installation")
    ]


def test_only_an_admin_erases_the_installation(client: TestClient) -> None:
    service = client.app.state.services.erase  # type: ignore[attr-defined]
    assert client.portal is not None

    async def as_owner() -> str:
        token = current_scope.set(ProjectScope("default", "owner"))
        try:
            await service.erase("installation", "AgentForge")
        except Exception as exc:
            return str(getattr(exc, "code", exc))
        finally:
            current_scope.reset(token)
        return "erased"

    assert client.portal.call(as_owner) == "forbidden"
