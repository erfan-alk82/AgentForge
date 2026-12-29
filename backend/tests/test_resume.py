"""Team runs survive a restart: stop the server during each stage, start it again, resume."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.agent.graph import GraphWorkflow, Stage
from agentforge.agent.loop import Decision
from agentforge.agent.roles import Member
from agentforge.agent.turns import UNKNOWN_OUTCOME
from agentforge.agent.workspace import Workspace
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec

POLL_S = 30.0  # a team run has taken 7 s on a busy machine; CI runners are slower
PLAN = {"steps": [{"title": "First", "detail": "a"}, {"title": "Second", "detail": "b"}]}
REVIEW = {"verdict": "approve", "summary": "Looks good", "issues": []}


class Team:
    """A scripted planner -> executor (2 steps) -> reviewer that can hang at one stage."""

    def __init__(self, hang: str | None = None) -> None:
        self.hang = hang
        self.calls: list[str] = []

    async def handle(self, request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        system, brief = messages[0]["content"], messages[1]["content"]
        results = [m["content"] for m in messages if m["role"] == "tool"]
        # Told a call's outcome is unknown, a model does it again (and is asked to approve).
        if results and results[-1] != UNKNOWN_OUTCOME:
            return _reply("done")  # after an approved write
        if "Role: PLANNER" in system:
            label, reply = "planner", json.dumps(PLAN)
        elif "Role: REVIEWER" in system:
            label, reply = "reviewer", json.dumps(REVIEW)
        else:
            label = "step2" if "Current step 2" in brief else "step1"
            reply = f"{label} done"
        self.calls.append(label)
        if self.hang == label:
            await asyncio.Event().wait()  # never answers; only a shutdown ends it
        if self.hang == "approval" and label == "step2":
            return _write_call()
        return _reply(reply)


USAGE = {"prompt_tokens": 10, "completion_tokens": 1}


def _reply(content: str) -> httpx.Response:
    body = {"choices": [{"message": {"content": content}}], "usage": USAGE}
    return httpx.Response(200, json=body)


def _write_call() -> httpx.Response:
    call = {
        "id": "w1",
        "type": "function",
        "function": {
            "name": "write_file",
            "arguments": json.dumps({"path": "out.txt", "content": "x"}),
        },
    }
    return httpx.Response(
        200, json={"choices": [{"message": {"content": "", "tool_calls": [call]}}]}
    )


@contextmanager
def _server(settings: Settings, team: Team) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(team.handle))
    with TestClient(create_app(settings, http)) as api:
        yield api


def _until(check: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + POLL_S
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("timed out")


def _start_team_run(api: TestClient, workspace: Path) -> str:
    body = {"name": "Local", "kind": "openai_compatible", "base_url": "http://llm/v1", "model": "m"}
    provider = api.post("/api/v1/providers", json=body).json()["id"]
    run = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": provider, "mode": "team", "workspace": str(workspace)},
    )
    assert run.status_code == 201, run.text
    return run.json()["id"]


def _finished(api: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + POLL_S
    while True:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in ("completed", "failed", "cancelled"):
            return run
        if time.monotonic() > deadline:  # say where it got stuck
            events = api.get(f"/api/v1/runs/{run_id}/events.json").json()
            raise AssertionError(f"waiting for the run to end: {run} {events[-10:]}")
        time.sleep(0.02)


def _interrupt(settings: Settings, tmp_path: Path, hang: str) -> tuple[str, Team]:
    first = Team(hang=hang)
    with _server(settings, first) as api:
        run_id = _start_team_run(api, tmp_path)
        if hang == "approval":
            _until(lambda: api.get("/api/v1/approvals", params={"status": "pending"}).json())
        else:
            _until(lambda: hang in first.calls)
    return run_id, first  # leaving the block shuts the server down mid-stage


@pytest.mark.parametrize(
    ("hang", "before", "after"),
    [
        ("planner", ["planner"], ["planner", "step1", "step2", "reviewer"]),
        ("step1", ["planner", "step1"], ["step1", "step2", "reviewer"]),
        ("step2", ["planner", "step1", "step2"], ["step2", "reviewer"]),
        ("reviewer", ["planner", "step1", "step2", "reviewer"], ["reviewer"]),
    ],
)
def test_restart_during_each_stage_resumes_from_the_last_finished_one(
    settings: Settings, tmp_path: Path, hang: str, before: list[str], after: list[str]
) -> None:
    run_id, first = _interrupt(settings, tmp_path, hang)
    assert first.calls == before

    second = Team()
    with _server(settings, second) as api:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        assert run["status"] == "failed"
        assert run["error"] == "Interrupted by server restart."
        assert run["resumable"] is True
        assert next(r for r in api.get("/api/v1/runs").json() if r["id"] == run_id)["resumable"]

        resumed = api.post(f"/api/v1/runs/{run_id}/resume")
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["status"] == "running"
        done = _finished(api, run_id)

        assert done["status"] == "completed", done.get("error")
        assert second.calls == after, "finished stages are not run again"
        assert "Looks good" in done["result"]
        assert done["resumable"] is False
        # Tokens from before the restart are kept (the hung call never answered).
        answered = len(before) - 1 + len(after)
        assert (done["input_tokens"], done["output_tokens"]) == (10 * answered, answered)
        types = [e["type"] for e in api.get(f"/api/v1/runs/{run_id}/events.json").json()]
        assert types.count("run.started") == 1
        # Shutdown, then the next start closes open streams, then the resume.
        interrupted, failed = types.index("run.interrupted"), types.index("run.failed")
        assert interrupted < failed < types.index("run.resumed")
        assert types[-1] == "run.completed"
        again = api.post(f"/api/v1/runs/{run_id}/resume")
        assert again.status_code == 409


def test_approval_pending_at_shutdown_is_asked_again(settings: Settings, tmp_path: Path) -> None:
    run_id, _ = _interrupt(settings, tmp_path, "approval")

    second = Team(hang="approval")
    with _server(settings, second) as api:
        [old] = api.get("/api/v1/approvals", params={"status": "expired"}).json()
        assert api.post(f"/api/v1/runs/{run_id}/resume").status_code == 200

        [new] = _until(lambda: api.get("/api/v1/approvals", params={"status": "pending"}).json())
        assert new["id"] != old["id"] and new["tool"] == "write_file"
        assert api.get(f"/api/v1/runs/{run_id}").json()["status"] == "awaiting_approval"
        api.post(f"/api/v1/approvals/{new['id']}", json={"decision": "approve"})

        assert _finished(api, run_id)["status"] == "completed"
        assert second.calls[0] == "step2", "step 1 was kept"
        assert (tmp_path / "out.txt").read_text() == "x"


def test_only_interrupted_team_runs_resume(settings: Settings, tmp_path: Path) -> None:
    with _server(settings, Team()) as api:
        run_id = _start_team_run(api, tmp_path)
        assert _finished(api, run_id)["status"] == "completed"
        refused = api.post(f"/api/v1/runs/{run_id}/resume")
        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "run_not_resumable"
        assert api.post("/api/v1/runs/nope/resume").status_code == 404


# -- the checkpoint itself --------------------------------------------------------


class Scripted:
    def __init__(self) -> None:
        self.seen: list[str] = []

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        name = messages[0].content.split("[", 1)[1].split("]", 1)[0]
        self.seen.append(name)
        return AssistantTurn(f"{name} done.")


@pytest.mark.anyio
async def test_checkpoints_are_written_after_each_node_and_restore_the_state(
    tmp_path: Path,
) -> None:
    model = Scripted()
    saved: list[dict[str, Any]] = []

    async def checkpoint(state: dict[str, Any]) -> None:
        saved.append(state)

    async def emit(_kind: str, _data: dict[str, Any]) -> None:
        return None

    async def approve(_call: ToolCall) -> Decision:
        return Decision(True)

    def flow() -> GraphWorkflow:
        stages = [
            Stage("a", "executor", "A", Member(model, instructions="[A]", max_steps=2)),
            Stage("b", "executor", "B", Member(model, instructions="[B]", max_steps=2)),
        ]
        workspace = Workspace(tmp_path, max_output_chars=1000, command_timeout_s=5)
        return GraphWorkflow(
            stages,
            [("a", "b")],
            workspace,
            emit=emit,
            request_approval=approve,
            checkpoint=checkpoint,
        )

    await flow().run("go")
    assert [sorted(s["outputs"]) for s in saved] == [["a"], ["a", "b"]]

    model.seen.clear()
    report = await flow().run("go", resume=saved[0])
    assert model.seen == ["B"]
    assert "A done." in report and "B done." in report
    assert await flow().run("go", resume={"version": 99})  # unknown versions start over
