"""Continue a failed or cancelled team task, with another model if needed (ADR 0049)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.config import Settings
from tests.test_resume import PLAN, REVIEW, _finished, _reply, _server, _until


class Models:
    """Two scripted models: "bad" breaks in the executor's second step, "good" never does."""

    def __init__(self, fault: str) -> None:
        self.fault = fault
        self.calls: list[tuple[str, str]] = []
        self.briefs: list[str] = []

    async def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        model, messages = body["model"], body["messages"]
        system, brief = messages[0]["content"], messages[1]["content"]
        if "Role: PLANNER" in system:
            label, reply = "planner", json.dumps(PLAN)
        elif "Role: REVIEWER" in system:
            label, reply = "reviewer", json.dumps(REVIEW)
        else:
            label = "step2" if "Current step 2" in brief else "step1"
            reply = f"{label} done"
        self.calls.append((model, label))
        self.briefs.append(brief)
        if model == "bad" and label == "step2":
            return await self._break(messages)
        return _reply(reply)

    async def _break(self, messages: list[dict[str, Any]]) -> httpx.Response:
        if self.fault == "quota":
            return httpx.Response(429, json={"error": {"message": "insufficient_quota"}})
        if self.fault == "key":
            return httpx.Response(401, json={"error": {"message": "invalid api key"}})
        if self.fault == "hang":
            await asyncio.Event().wait()
        # "steps": never finishes, one tool call after another.
        call = {"id": f"c{len(messages)}", "type": "function"}
        call["function"] = {"name": "list_files", "arguments": "{}"}
        message = {"content": "", "tool_calls": [call]}
        return httpx.Response(200, json={"choices": [{"message": message}]})


def _provider(api: TestClient, model: str) -> str:
    body = {"name": model, "kind": "openai_compatible", "base_url": "http://llm/v1", "model": model}
    return api.post("/api/v1/providers", json=body).json()["id"]


def _start(api: TestClient, workspace: Path) -> tuple[str, str]:
    workspace.mkdir(exist_ok=True)  # apart from the server's own data folder
    bad, good = _provider(api, "bad"), _provider(api, "good")
    body = {"task": "t", "provider_id": bad, "mode": "team", "workspace": str(workspace)}
    run = api.post("/api/v1/runs", json=body)
    assert run.status_code == 201, run.text
    return run.json()["id"], good


@pytest.mark.parametrize(
    ("fault", "code"),
    [("quota", "provider_quota"), ("key", "provider_auth"), ("steps", "step_limit")],
)
def test_a_failed_task_continues_on_another_model(
    settings: Settings, tmp_path: Path, fault: str, code: str
) -> None:
    models = Models(fault)
    with _server(settings, models) as api:  # type: ignore[arg-type]
        run_id, good = _start(api, tmp_path / "work")
        failed = _finished(api, run_id)
        assert (failed["status"], failed["error_code"]) == ("failed", code)
        assert failed["resumable"] and failed["suggestion"]

        preview = api.get(f"/api/v1/runs/{run_id}/continuation").json()
        assert preview["can_continue"] and preview["folder_checked"]
        states = [step["state"] for step in preview["steps"]]
        assert states == ["finished", "stopped", "pending"]

        models.calls.clear()
        resumed = api.post(f"/api/v1/runs/{run_id}/resume", json={"provider_id": good})
        assert resumed.status_code == 200, resumed.text
        done = _finished(api, run_id)

        assert done["status"] == "completed", done.get("error")
        assert models.calls == [("good", "step2"), ("good", "reviewer")]
        assert done["error_code"] is None and not done["resumable"]
        assert {agent["model"] for agent in done["agents"]} == {"good"}
        assert done["input_tokens"] > failed["input_tokens"]
        events = api.get(f"/api/v1/runs/{run_id}/events.json").json()
        [again] = [e["data"] for e in events if e["type"] == "run.resumed"]
        assert again["model"] == "good"
        assert any("stopped part-way" in brief for brief in models.briefs)


def test_only_the_stopped_agent_switches_model_when_asked(
    settings: Settings, tmp_path: Path
) -> None:
    models = Models("quota")
    with _server(settings, models) as api:  # type: ignore[arg-type]
        run_id, good = _start(api, tmp_path / "work")
        _finished(api, run_id)
        models.calls.clear()
        body = {"provider_id": good, "scope": "failing", "instruction": "Keep it short."}
        assert api.post(f"/api/v1/runs/{run_id}/resume", json=body).status_code == 200
        done = _finished(api, run_id)
        assert done["status"] == "completed", done.get("error")
        assert models.calls == [("good", "step2"), ("bad", "reviewer")]
        assert "Keep it short." in models.briefs[-2]


def test_a_cancelled_task_continues_once_and_asks_about_changed_files(
    settings: Settings, tmp_path: Path
) -> None:
    models = Models("hang")
    with _server(settings, models) as api:  # type: ignore[arg-type]
        run_id, good = _start(api, tmp_path / "work")
        _until(lambda: ("bad", "step2") in models.calls)
        stopped = api.post(f"/api/v1/runs/{run_id}/cancel").json()
        assert stopped["resumable"]
        cancelled = _finished(api, run_id)
        assert (cancelled["status"], cancelled["error_code"]) == ("cancelled", "cancelled")

        (tmp_path / "work" / "mine.txt").write_text("edited meanwhile", encoding="utf-8")
        preview = api.get(f"/api/v1/runs/{run_id}/continuation").json()
        assert preview["changed_files"] == ["mine.txt"]

        url = f"/api/v1/runs/{run_id}/resume"
        refused = api.post(url, json={"provider_id": good})
        assert refused.json()["error"]["code"] == "folder_changed"
        body = {"provider_id": good, "accept_changes": True}
        assert api.post(url, json=body).status_code == 200
        second = api.post(url, json=body)
        assert second.status_code == 409
        assert _finished(api, run_id)["status"] == "completed"


def test_a_single_agent_task_says_why_it_cannot_continue(
    settings: Settings, tmp_path: Path
) -> None:
    with _server(settings, Models("key")) as api:  # type: ignore[arg-type]
        body = {"task": "t", "provider_id": _provider(api, "good"), "workspace": str(tmp_path)}
        run_id = api.post("/api/v1/runs", json=body).json()["id"]
        _finished(api, run_id)
        preview = api.get(f"/api/v1/runs/{run_id}/continuation").json()
        assert not preview["can_continue"] and preview["why_not"]
