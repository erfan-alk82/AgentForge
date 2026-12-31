"""A task stopped inside an agent's turn continues from its last step (ADR 0050)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from agentforge.agent.turns import UNKNOWN_OUTCOME
from agentforge.config import Settings
from tests.test_resume import _finished, _reply, _server, _until, _write_call


class Writer:
    """One agent: lists files, writes a file, then summarises. Can hang at one request."""

    def __init__(self, hang_at: int = 0) -> None:
        self.hang_at = hang_at
        self.requests: list[list[dict[str, Any]]] = []

    async def handle(self, request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        self.requests.append(messages)
        if len(self.requests) == self.hang_at:
            await asyncio.Event().wait()
        # A real model tries again when it is told the outcome is unknown.
        results = [m for m in messages if m["role"] == "tool" and m["content"] != UNKNOWN_OUTCOME]
        if not results:
            call = {"id": "l1", "type": "function"}
            call["function"] = {"name": "list_files", "arguments": "{}"}
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "", "tool_calls": [call]}}]}
            )
        if len(results) == 1:
            return _write_call()
        return _reply("done")


def _start(api: Any, workspace: Path, files: str = "auto") -> str:
    workspace.mkdir(exist_ok=True)
    body = {"name": "m", "kind": "openai_compatible", "base_url": "http://llm/v1", "model": "m"}
    provider = api.post("/api/v1/providers", json=body).json()["id"]
    run = api.post(
        "/api/v1/runs",
        json={
            "task": "write it",
            "provider_id": provider,
            "workspace": str(workspace),
            "permissions": {"files": files, "commands": "ask", "github": "ask"},
        },
    )
    assert run.status_code == 201, run.text
    return run.json()["id"]


def _resume(api: Any, run_id: str) -> None:
    response = api.post(f"/api/v1/runs/{run_id}/resume", json={"accept_changes": True})
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("hang_at", [1, 2, 3])
def test_a_restart_loses_at_most_the_step_that_was_running(
    settings: Settings, tmp_path: Path, hang_at: int
) -> None:
    first = Writer(hang_at)
    with _server(settings, first) as api:  # type: ignore[arg-type]
        run_id = _start(api, tmp_path / "work")
        _until(lambda: len(first.requests) == hang_at)

    second = Writer()
    with _server(settings, second) as api:  # type: ignore[arg-type]
        _resume(api, run_id)
        done = _finished(api, run_id)
        assert done["status"] == "completed", done.get("error")
        # Only the request that never got an answer is made again.
        assert len(second.requests) == 4 - hang_at
        results = [m for m in second.requests[0] if m["role"] == "tool"]
        assert len(results) == hang_at - 1


def test_a_call_with_an_unknown_outcome_is_not_repeated_without_approval(
    settings: Settings, tmp_path: Path
) -> None:
    first = Writer()
    with _server(settings, first) as api:  # type: ignore[arg-type]
        run_id = _start(api, tmp_path / "work", files="ask")
        _until(lambda: api.get("/api/v1/approvals", params={"status": "pending"}).json())

    second = Writer()
    with _server(settings, second) as api:  # type: ignore[arg-type]
        # The task may now change files by itself; the call that was open must still ask.
        body = {"permissions": {"files": "auto", "commands": "ask", "github": "ask"}}
        assert api.post(f"/api/v1/runs/{run_id}/resume", json=body).status_code == 200
        _until(lambda: second.requests)
        assert second.requests[0][-2]["content"] == UNKNOWN_OUTCOME
        assert "continuing" in second.requests[0][-1]["content"]
        # Its open call is answered as unknown; the model asks for the same write again.
        second_write = _until(
            lambda: api.get("/api/v1/approvals", params={"status": "pending"}).json()
        )
        assert second_write[0]["tool"] == "write_file"
        inbox = api.get("/api/v1/approvals/inbox").json()
        assert "may already have run" in inbox[0]["approval_reason"]
        assert not (tmp_path / "work" / "out.txt").exists()


def test_another_provider_format_takes_over_mid_turn(settings: Settings, tmp_path: Path) -> None:
    seen: list[dict[str, Any]] = []
    calls = 0

    async def handle(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        body = json.loads(request.content)
        if request.url.path.endswith("/messages"):  # the Anthropic format
            seen.append(body)
            return httpx.Response(
                200, json={"content": [{"type": "text", "text": "done"}], "usage": {}}
            )
        calls += 1
        if calls == 2:
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        call = {"id": "l1", "type": "function"}
        call["function"] = {"name": "list_files", "arguments": "{}"}
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "", "tool_calls": [call]}}]}
        )

    class Both:
        pass

    both = Both()
    both.handle = handle  # type: ignore[attr-defined]
    with _server(settings, both) as api:  # type: ignore[arg-type]
        run_id = _start(api, tmp_path / "work")
        assert _finished(api, run_id)["error_code"] == "provider_auth"
        other = {"name": "other", "kind": "anthropic", "model": "c", "api_key": "test-key"}
        other["base_url"] = "http://llm/v1"
        created = api.post("/api/v1/providers", json=other).json()
        assert "id" in created, created
        provider = created["id"]
        response = api.post(f"/api/v1/runs/{run_id}/resume", json={"provider_id": provider})
        assert response.status_code == 200, response.text
        done = _finished(api, run_id)
        assert done["status"] == "completed", done.get("error")
        blocks = [b for m in seen[0]["messages"] for b in m["content"] if isinstance(b, dict)]
        assert [b["type"] for b in blocks if b["type"].startswith("tool_")] == [
            "tool_use",
            "tool_result",
        ]
