"""Device runners (#72): a second computer does the file work of a task."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge import __main__ as cli
from agentforge.agent.workspace import Workspace, WorkspaceError
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.errors import AppError
from agentforge.runner_client import check_server, execute
from agentforge.runners import RunnerHub

PASSWORD = "correct horse battery"


def _workspace(folder: Path) -> Workspace:
    return Workspace(folder, max_output_chars=10_000, command_timeout_s=10)


@pytest.mark.anyio
async def test_a_call_is_answered_by_the_device(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("from the device", encoding="utf-8")
    hub = RunnerHub()
    runner, token = hub.register("u", "p", "laptop", "Linux")

    async def device() -> None:
        job = await hub.next_job(hub.authenticate(token), wait_s=5)
        assert job is not None
        ok, output = await execute(_workspace(tmp_path), job, allow_commands=False)
        hub.finish(runner, job["id"], ok, output)

    answer, _ = await asyncio.gather(
        hub.call(runner.id, "call", "read_file", {"path": "note.txt"}, 5), device()
    )

    assert answer is not None and "from the device" in answer


@pytest.mark.anyio
@pytest.mark.parametrize(
    "job",
    [
        {"kind": "call", "tool": "read_file", "arguments": {"path": "../outside.txt"}},
        {"kind": "call", "tool": "run_command", "arguments": {"command": "echo no"}},
        {"kind": "call", "tool": "github_create_issue", "arguments": {}},
    ],
)
async def test_the_device_refuses_what_it_should(tmp_path: Path, job: dict[str, Any]) -> None:
    folder = tmp_path / "repo"
    folder.mkdir()
    (tmp_path / "outside.txt").write_text("secret", encoding="utf-8")

    ok, output = await execute(_workspace(folder), job, allow_commands=False)

    assert not ok and "secret" not in (output or "")


@pytest.mark.anyio
async def test_a_task_uses_only_its_owners_runner() -> None:
    hub = RunnerHub()
    runner, _ = hub.register("max", "p", "laptop", "Linux")

    assert hub.require_mine(runner.id, "max", "p") is runner
    for user, project in (("olga", "p"), ("max", "other")):
        with pytest.raises(AppError):
            hub.require_mine(runner.id, user, project)
    with pytest.raises(AppError, match="Register"):
        hub.authenticate("not-the-token")


@pytest.mark.anyio
async def test_a_silent_runner_is_offline_and_times_out() -> None:
    now = [0.0]
    hub = RunnerHub(clock=lambda: now[0])
    runner, _ = hub.register("u", "p", "laptop", "Linux")

    with pytest.raises(WorkspaceError, match="in time"):
        await hub.call(runner.id, "call", "read_file", {}, 0.01)
    now[0] = 3600
    with pytest.raises(AppError, match="connected"):
        hub.require_mine(runner.id, "u", "p")


def test_plain_http_to_another_host_is_refused() -> None:
    assert check_server("http://127.0.0.1:8000/", insecure=False) == "http://127.0.0.1:8000"
    assert check_server("https://team.example", insecure=False) == "https://team.example"
    with pytest.raises(ValueError, match="not encrypted"):
        check_server("http://team.example", insecure=False)


@pytest.fixture
def server(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    users = replace(settings, auth_mode="users")
    monkeypatch.setattr(cli.Settings, "from_env", classmethod(lambda cls: users))
    monkeypatch.setattr(cli, "_new_password", lambda: PASSWORD)
    assert cli.main(["users", "add", "ada", "--admin"]) == 0
    with TestClient(create_app(users)) as client:
        yield client


def test_a_second_device_joins_and_runs_a_tool(server: TestClient, tmp_path: Path) -> None:
    """The HTTP round trip: register, take a job, answer it."""
    login = server.post("/api/v1/auth/login", json={"name": "ada", "password": PASSWORD})
    user = {"Authorization": f"Bearer {login.json()['token']}"}
    server.cookies.clear()
    registered = server.post(
        "/api/v1/runners", headers=user, json={"name": "laptop", "system": "Linux"}
    ).json()
    device = {"Authorization": f"Bearer {registered['token']}"}
    hub: RunnerHub = server.app.state.services.runner_hub  # type: ignore[attr-defined]
    answers: list[str | None] = []

    def ask() -> None:
        async def call() -> str | None:
            return await hub.call(registered["id"], "call", "list_directory", {}, 10)

        assert server.portal is not None
        answers.append(server.portal.call(call))

    asking = threading.Thread(target=ask)
    asking.start()
    job = server.get("/api/v1/runner-agent/jobs", headers=device).json()["job"]
    done = server.post(
        f"/api/v1/runner-agent/jobs/{job['id']}",
        headers=device,
        json={"ok": True, "output": "main.py"},
    )
    asking.join(timeout=10)

    assert done.status_code == 204 and answers == ["main.py"]
    assert [r["name"] for r in server.get("/api/v1/runners", headers=user).json()] == ["laptop"]
    assert server.get("/api/v1/runner-agent/jobs", headers=user).status_code == 401
