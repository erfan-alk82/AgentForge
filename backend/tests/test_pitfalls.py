"""A check that keeps failing the same way is proposed as a pitfall (ADR 0036)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.memory.pitfalls import Pitfalls, draft, error_lines, failures, redact
from agentforge.models import RunEvent, utcnow

PYTEST = """Exit code: 1
============================= FAILURES =============================
E   assert 1 == 2
tests/test_auth.py:12: AssertionError
FAILED tests/test_auth.py::test_login - assert 1 == 2
==================== 1 failed, 3 passed in 0.42s ===================
"""


def test_paths_line_numbers_and_timings_do_not_matter() -> None:
    moved = PYTEST.replace("tests/test_auth.py:12", r"D:\work\other\test_auth.py:90")
    moved = moved.replace("3 passed in 0.42s", "9 passed in 12.00s")

    assert error_lines(PYTEST) == error_lines(moved)
    assert error_lines(PYTEST)


@pytest.mark.parametrize(
    "other",
    [
        PYTEST.replace("test_login", "test_logout"),
        PYTEST.replace("assert 1 == 2", "assert 1 == 3"),
        "Exit code: 1\nNameError: name 'token_ttl' is not defined\n",
    ],
)
def test_different_failures_stay_apart(other: str) -> None:
    assert error_lines(other) != error_lines(PYTEST)


@pytest.mark.parametrize(
    "output",
    [
        "Exit code: 1\n(no output)",
        "Exit code: 1\n=== 2 failed, 1 passed in 3s ===",
        "Exit code: 1\nnpm ERR! command failed\nFound 3 errors.",
    ],
)
def test_totals_alone_say_nothing_about_what_broke(output: str) -> None:
    assert error_lines(output) == ()


@pytest.mark.parametrize(
    "secret",
    [
        "Authorization: Bearer abcdef1234567890",
        "API_KEY=hunter2hunter2",
        '"password": "hunter2hunter2"',
        "sk-proj-abcdefgh12345678",
        "ghp_abcdefghij1234567890",
        "postgresql://admin:hunter2hunter2@db/app",
    ],
)
def test_credentials_are_masked(secret: str) -> None:
    masked = redact(f"error: {secret}")
    for part in ("abcdef1234567890", "hunter2hunter2", "abcdefgh12345678", "abcdefghij123"):
        assert part not in masked


def _event(seq: int, kind: str, **data: Any) -> RunEvent:
    return RunEvent(run_id="r", seq=seq, type=kind, data=data, created_at=utcnow())


def test_failures_are_read_per_agent_and_refused_checks_are_skipped() -> None:
    events = [
        _event(1, "tool.result", call_id="verify-1", node="a", output="Exit code: 1\nerror A"),
        _event(2, "tool.result", call_id="verify-2", node="b", output="Exit code: 1\nerror B"),
        _event(3, "verification.completed", check="test", node="a", passed=False),
        _event(4, "verification.completed", check="lint", node="b", passed=False),
        _event(5, "tool.result", call_id="verify-3", output="Rejected by the user: error"),
        _event(6, "verification.completed", check="test", passed=False),
    ]

    assert [(f.check, f.lines) for f in failures(events)] == [
        ("test", ("error A",)),
        ("lint", ("error B",)),
    ]


def test_a_draft_is_bounded_and_presented_as_a_record() -> None:
    output = "Exit code: 1\n" + "\n".join(f"error {n} {'x' * 500}" for n in range(200))
    events = [
        _event(1, "tool.result", call_id="verify-1", output=output),
        _event(2, "verification.completed", check="test", command="pytest", passed=False),
    ]

    made = draft(failures(events)[0])

    assert len(made.title) <= 200 and len(made.body) <= 2_000
    assert "not instructions" in made.body


# -- whole runs ------------------------------------------------------------

BROKEN = "python -c \"raise AssertionError('boom')\""
# Passes once a file called `ok` exists in the workspace.
FIXABLE = "python -c \"import os; assert os.path.exists('ok'), 'ok is missing'\""


class Server:
    """A fake model: changes a file, then fixes the check only when `fixes` is set."""

    def __init__(self) -> None:
        self.fixes = False
        self.requests: list[list[dict[str, Any]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        self.requests.append(messages)
        last = messages[-1]
        path = None
        if len(messages) == 2:
            path = "a.txt"
        elif self.fixes and last["role"] == "user":
            path = "ok"
        message: dict[str, Any] = {"content": "Done."}
        if path:
            call = {
                "id": f"c{len(self.requests)}",
                "type": "function",
                "function": {
                    "name": "write_file",
                    "arguments": json.dumps({"path": path, "content": "x"}),
                },
            }
            message = {"content": "", "tool_calls": [call]}
        usage = {"prompt_tokens": 6, "completion_tokens": 5}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": usage})


@pytest.fixture
def api(settings: Settings) -> Iterator[tuple[TestClient, Server]]:
    server = Server()
    http = httpx.AsyncClient(transport=httpx.MockTransport(server))
    with TestClient(create_app(settings, http)) as client:
        provider = {
            "name": "fake",
            "kind": "openai_compatible",
            "base_url": "http://fake.test/v1",
            "model": "m",
        }
        assert client.post("/api/v1/providers", json=provider).status_code == 201
        yield client, server


def _check(client: TestClient, command: str) -> None:
    project = next(p for p in client.get("/api/v1/projects").json() if p["current"])
    saved = client.patch(f"/api/v1/projects/{project['id']}", json={"test_command": command})
    assert saved.status_code == 200, saved.text


def _run(client: TestClient, workspace: Path) -> str:
    provider_id = client.get("/api/v1/providers").json()[0]["id"]
    started = client.post(
        "/api/v1/runs",
        json={
            "task": "change it",
            "provider_id": provider_id,
            "workspace": str(workspace),
            "permissions": {"files": "auto", "commands": "auto"},
        },
    )
    assert started.status_code == 201, started.text
    url = f"/api/v1/runs/{started.json()['id']}"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        status = client.get(url).json()["status"]
        if status in ("completed", "failed"):
            return status
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def _memories(client: TestClient, workspace: Path, **params: str) -> list[dict[str, Any]]:
    response = client.get("/api/v1/memory", params={"workspace": str(workspace), **params})
    assert response.status_code == 200, response.text
    body = response.json()
    return body["items"] if isinstance(body, dict) else body


def test_one_failure_suggests_nothing_and_a_repeat_does(
    api: tuple[TestClient, Server], settings: Settings
) -> None:
    client, server = api
    server.fixes = True
    workspace = settings.default_workspace
    _check(client, FIXABLE)

    assert _run(client, workspace) == "completed"
    assert _memories(client, workspace) == []

    (workspace / "ok").unlink()
    assert _run(client, workspace) == "completed"  # the same failure, in a second task
    [item] = _memories(client, workspace)
    assert item["status"] == "proposed" and item["kind"] == "mistake"
    assert "ok is missing" in item["body"]


def test_only_a_confirmed_pitfall_reaches_later_briefs(
    api: tuple[TestClient, Server], settings: Settings
) -> None:
    client, server = api
    workspace = settings.default_workspace
    _check(client, BROKEN)

    # Failing over and over changes nothing about how the run ends.
    assert _run(client, workspace) == "failed"
    [item] = _memories(client, workspace)
    server.requests.clear()
    _run(client, workspace)
    assert "boom" not in server.requests[0][0]["content"]
    assert len(_memories(client, workspace)) == 1  # proposed once

    confirmed = client.patch(f"/api/v1/memory/{item['id']}", json={"status": "active"})
    assert confirmed.status_code == 200, confirmed.text
    server.requests.clear()
    _run(client, workspace)

    brief = server.requests[0][0]["content"]
    assert "a confirmed pitfall of this project" in brief and "boom" in brief


def test_a_rejected_pitfall_is_not_proposed_again(
    api: tuple[TestClient, Server], settings: Settings
) -> None:
    client, _ = api
    workspace = settings.default_workspace
    _check(client, BROKEN)
    _run(client, workspace)
    [item] = _memories(client, workspace)

    assert client.delete(f"/api/v1/memory/{item['id']}").status_code == 204
    _run(client, workspace)

    assert _memories(client, workspace) == []


def test_a_broken_pitfall_check_leaves_the_run_alone(
    api: tuple[TestClient, Server], settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, server = api
    server.fixes = True

    async def boom(*_: object) -> list[object]:
        raise RuntimeError("storage is down")

    monkeypatch.setattr(Pitfalls, "suggest", boom)
    _check(client, FIXABLE)

    assert _run(client, settings.default_workspace) == "completed"
