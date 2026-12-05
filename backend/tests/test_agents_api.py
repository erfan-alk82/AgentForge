"""Agent profiles, team composition, per-role providers, and continuing runs."""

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

POLL_S = 10.0
PLAN = {"steps": [{"title": "Write notes", "detail": "notes.md"}]}


def _reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def _model(request: httpx.Request) -> httpx.Response:
    """Answers by role; the host tells us which provider was called."""
    messages = json.loads(request.content)["messages"]
    system = messages[0]["content"] if messages[0]["role"] == "system" else ""
    if "Role: PLANNER" in system:
        return _reply(json.dumps(PLAN))
    if "Role: REVIEWER" in system:
        return _reply(json.dumps({"verdict": "approve", "summary": "fine"}))
    return _reply(f"done by {request.url.host}")


@pytest.fixture
def calls() -> list[str]:
    return []


@pytest.fixture
def api(settings: Settings, calls: list[str]) -> Iterator[TestClient]:
    def handler(request: httpx.Request) -> httpx.Response:
        system = json.loads(request.content)["messages"][0]["content"]
        role = next((r for r in ("PLANNER", "REVIEWER") if f"Role: {r}" in system), "OTHER")
        calls.append(f"{request.url.host}:{role}")
        return _model(request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, http)) as client:
        yield client


def _provider(api: TestClient, host: str) -> str:
    body = {
        "name": host,
        "kind": "openai_compatible",
        "base_url": f"http://{host}/v1",
        "model": host,
    }
    return api.post("/api/v1/providers", json=body).json()["id"]


def _wait(api: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + POLL_S
    while time.monotonic() < deadline:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in ("completed", "failed", "cancelled"):
            return run
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def test_default_agents_and_team_exist(api: TestClient) -> None:
    agents = api.get("/api/v1/agents").json()
    team = api.get("/api/v1/team").json()

    assert {a["role"] for a in agents} == {"planner", "executor", "reviewer"}
    by_id = {a["id"]: a for a in agents}
    assert {role: by_id[i]["role"] for role, i in team.items()} == {
        "planner": "planner",
        "executor": "executor",
        "reviewer": "reviewer",
    }


def test_agent_crud_and_validation(api: TestClient) -> None:
    created = api.post(
        "/api/v1/agents",
        json={"name": "Docs writer", "role": "executor", "tools": ["read_file", "write_file"]},
    )
    unknown_tool = api.post(
        "/api/v1/agents", json={"name": "X", "role": "executor", "tools": ["rm_rf"]}
    )
    unknown_provider = api.post(
        "/api/v1/agents", json={"name": "X", "role": "executor", "provider_id": "nope"}
    )
    agent = created.json()
    edited = api.put(
        f"/api/v1/agents/{agent['id']}",
        json={**agent, "instructions": "Write clear docs.", "max_steps": 10},
    ).json()

    assert created.status_code == 201 and agent["tools"] == ["read_file", "write_file"]
    assert unknown_tool.status_code == 400 and unknown_provider.status_code == 404
    assert edited["instructions"] == "Write clear docs." and edited["max_steps"] == 10
    assert api.delete(f"/api/v1/agents/{agent['id']}").status_code == 204


def test_team_rules(api: TestClient) -> None:
    team = api.get("/api/v1/team").json()
    reviewer_id = team["reviewer"]

    wrong_role = api.put("/api/v1/team", json={"executor": reviewer_id})
    delete_member = api.delete(f"/api/v1/agents/{reviewer_id}")

    assert wrong_role.status_code == 400
    assert delete_member.status_code == 409, "an agent in the team cannot be deleted"


def test_team_roles_use_their_own_providers(
    api: TestClient, calls: list[str], tmp_path: Path
) -> None:
    default = _provider(api, "default-llm")
    cheap = _provider(api, "cheap-llm")
    team = api.get("/api/v1/team").json()
    planner = api.get("/api/v1/agents").json()
    planner = next(a for a in planner if a["id"] == team["planner"])
    api.put(f"/api/v1/agents/{planner['id']}", json={**planner, "provider_id": cheap})

    run = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": default, "mode": "team", "workspace": str(tmp_path)},
    ).json()
    finished = _wait(api, run["id"])

    assert finished["status"] == "completed"
    assert "cheap-llm:PLANNER" in calls and "default-llm:REVIEWER" in calls
    assert not any(c == "default-llm:PLANNER" for c in calls)
    shown = {a["role"]: a["provider_name"] for a in finished["agents"]}
    assert shown == {"planner": "cheap-llm", "executor": "default-llm", "reviewer": "default-llm"}
    assert finished["provider_id"] == default, "the run keeps the task's chosen model"
    events = api.get(f"/api/v1/runs/{run['id']}/events.json").json()
    started = [e["data"] for e in events if e["type"] == "agent.started"]
    assert started[0]["agent_name"] == "Planner" and started[0]["model"] == "cheap-llm"
    finished_events = [e["data"] for e in events if e["type"] == "agent.finished"]
    assert all("input_tokens" in d for d in finished_events)


def test_continue_a_run_carries_context_and_workspace(api: TestClient, tmp_path: Path) -> None:
    provider = _provider(api, "default-llm")
    first = api.post(
        "/api/v1/runs",
        json={"task": "write a script", "provider_id": provider, "workspace": str(tmp_path)},
    ).json()
    _wait(api, first["id"])

    follow_up = api.post(
        "/api/v1/runs",
        json={"task": "now document it", "provider_id": provider, "parent_run_id": first["id"]},
    ).json()
    done = _wait(api, follow_up["id"])

    assert done["parent_run_id"] == first["id"]
    assert done["context_run_ids"] == [first["id"]]
    assert done["workspace"] == first["workspace"], "continuations stay in the same folder"


def test_context_rules(api: TestClient, tmp_path: Path) -> None:
    provider = _provider(api, "default-llm")

    missing = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": provider, "context_run_ids": ["nope"]},
    )
    too_many = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": provider, "context_run_ids": [str(i) for i in range(6)]},
    )

    assert missing.status_code == 404
    assert too_many.status_code == 422
