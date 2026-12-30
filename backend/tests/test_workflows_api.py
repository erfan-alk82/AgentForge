"""Workflows and skills over the API, and how runs use them."""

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
SKILL_MD = """---
name: tdd-workflow
description: "Write the failing test first."
metadata:
  origin: ECC
---
# TDD
Always write a failing test before the fix.
"""


class FakeWorld:
    """A model that records system prompts and briefs, plus a fake GitHub catalogue."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.briefs: list[str] = []
        self.tools: list[list[str]] = []
        self.catalog_calls = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            if "/contents/" not in request.url.path:
                return httpx.Response(404, json={"message": "Not Found"})  # commits, licence
            self.catalog_calls += 1
            listing = [
                {"name": "tdd-workflow", "type": "dir"},
                {"name": "README.md", "type": "file"},
                {"name": "../evil", "type": "dir"},
            ]
            return httpx.Response(200, json=listing)
        if request.url.host == "raw.githubusercontent.com":
            if request.url.path.endswith("/skills/tdd-workflow/SKILL.md"):
                return httpx.Response(200, text=SKILL_MD)
            return httpx.Response(404, text="404: Not Found")
        body = json.loads(request.content)
        messages = body["messages"]
        self.prompts.append(messages[0]["content"])
        self.briefs.append(messages[1]["content"])
        self.tools.append([t["function"]["name"] for t in body.get("tools", [])])
        if "Role: REVIEWER" in messages[0]["content"]:
            return _reply(json.dumps({"verdict": "approve", "summary": "ok"}))
        return _reply("done")


def _reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


@pytest.fixture
def world() -> FakeWorld:
    return FakeWorld()


@pytest.fixture
def api(settings: Settings, world: FakeWorld) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(world.handle))
    with TestClient(create_app(settings, http)) as client:
        yield client


def _provider(api: TestClient) -> str:
    body = {
        "name": "Local",
        "kind": "openai_compatible",
        "base_url": "http://llm/v1",
        "model": "m",
    }
    return api.post("/api/v1/providers", json=body).json()["id"]


def _agents(api: TestClient) -> dict[str, dict[str, Any]]:
    return {a["role"]: a for a in api.get("/api/v1/agents").json()}


def _wait(api: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + POLL_S
    while time.monotonic() < deadline:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in ("completed", "failed", "cancelled"):
            return run
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def test_default_workflow_mirrors_the_team(api: TestClient) -> None:
    [workflow] = api.get("/api/v1/workflows").json()

    assert workflow["is_default"] and workflow["name"] == "Plan, build, review"
    assert [n["id"] for n in workflow["nodes"]] == ["planner", "executor", "reviewer"]
    assert [(e["source"], e["target"]) for e in workflow["edges"]] == [
        ("planner", "executor"),
        ("executor", "reviewer"),
    ]


def test_workflow_validation(api: TestClient) -> None:
    coder = _agents(api)["executor"]["id"]
    node = {"id": "a", "agent_id": coder}

    loop = api.post(
        "/api/v1/workflows",
        json={
            "name": "Loop",
            "nodes": [node, {**node, "id": "b"}],
            "edges": [{"source": "a", "target": "b"}, {"source": "b", "target": "a"}],
        },
    )
    unknown_agent = api.post(
        "/api/v1/workflows", json={"name": "X", "nodes": [{"id": "a", "agent_id": "nope"}]}
    )
    dangling = api.post(
        "/api/v1/workflows",
        json={"name": "X", "nodes": [node], "edges": [{"source": "a", "target": "zz"}]},
    )
    empty = api.post("/api/v1/workflows", json={"name": "X", "nodes": []})

    assert loop.status_code == 400 and "loop" in loop.json()["error"]["message"]
    assert unknown_agent.status_code == 404
    assert dangling.status_code == 400
    assert empty.status_code == 422


def test_default_and_delete_rules(api: TestClient) -> None:
    coder = _agents(api)["executor"]
    [classic] = api.get("/api/v1/workflows").json()
    solo = api.post(
        "/api/v1/workflows",
        json={"name": "Solo", "nodes": [{"id": "only", "agent_id": coder["id"], "job": "All"}]},
    ).json()

    blocked = api.delete(f"/api/v1/workflows/{classic['id']}")
    api.post(f"/api/v1/workflows/{solo['id']}/default")
    allowed = api.delete(f"/api/v1/workflows/{classic['id']}")
    agent_in_use = api.delete(f"/api/v1/agents/{coder['id']}")

    assert blocked.status_code == 409
    assert allowed.status_code == 204
    assert agent_in_use.status_code == 409


def test_team_run_follows_a_custom_workflow(
    api: TestClient, world: FakeWorld, tmp_path: Path
) -> None:
    provider = _provider(api)
    coder = _agents(api)["executor"]["id"]
    flow = api.post(
        "/api/v1/workflows",
        json={
            "name": "Two builders",
            "nodes": [
                {"id": "api", "agent_id": coder, "job": "Build the API"},
                {"id": "docs", "agent_id": coder, "job": "Document it"},
            ],
            "edges": [{"source": "api", "target": "docs"}],
        },
    ).json()

    run = api.post(
        "/api/v1/runs",
        json={
            "task": "t",
            "provider_id": provider,
            "mode": "team",
            "workflow_id": flow["id"],
            "workspace": str(tmp_path),
        },
    ).json()
    done = _wait(api, run["id"])

    assert done["status"] == "completed"
    assert done["workflow_name"] == "Two builders"
    assert [(a["node_id"], a["job"]) for a in done["agents"]] == [
        ("api", "Build the API"),
        ("docs", "Document it"),
    ]
    names = [a["name"] for a in done["agents"]]
    assert names == ["Coder", "Coder"], "snapshots keep the agent's own name"
    assert any("Coder 2" in prompt for prompt in world.prompts), "stage names stay unique"


def test_skill_catalog_install_and_custom_skills(api: TestClient, world: FakeWorld) -> None:
    catalog = api.get("/api/v1/skills/catalog").json()
    api.get("/api/v1/skills/catalog")
    preview = api.get("/api/v1/skills/catalog/tdd-workflow").json()
    bad_name = api.get("/api/v1/skills/catalog/..%2Fetc")
    installed = api.post("/api/v1/skills/install", json={"name": "tdd-workflow"})
    missing = api.post("/api/v1/skills/install", json={"name": "no-such-skill"})
    custom = api.post(
        "/api/v1/skills",
        json={"name": "House style", "description": "Our rules", "body": "Use tabs."},
    )
    duplicate = api.post(
        "/api/v1/skills", json={"name": "House style", "description": "d", "body": "b"}
    )

    assert [s["name"] for s in catalog["skills"]] == ["tdd-workflow"], "dirs with safe names only"
    assert catalog["repo"] == "affaan-m/ECC"
    assert world.catalog_calls == 1, "the catalogue listing is cached"
    assert preview["description"] == "Write the failing test first."
    assert preview["body"].startswith("# TDD")
    assert bad_name.status_code in (400, 404)
    assert installed.status_code == 201 and installed.json()["source"] == "ecc"
    assert missing.status_code == 404
    assert custom.status_code == 201 and custom.json()["id"] == "house-style"
    assert duplicate.status_code == 409
    listed = {s["id"] for s in api.get("/api/v1/skills").json()}
    assert listed == {"tdd-workflow", "house-style"}


def test_runs_use_task_skills_and_agent_skills(
    api: TestClient, world: FakeWorld, tmp_path: Path
) -> None:
    provider = _provider(api)
    api.post(
        "/api/v1/skills",
        json={"name": "House style", "description": "Our rules", "body": "Use tabs."},
    )
    api.post(
        "/api/v1/skills",
        json={"name": "Release notes", "description": "How to write notes", "body": "Be brief."},
    )
    coder = _agents(api)["executor"]
    api.put(f"/api/v1/agents/{coder['id']}", json={**coder, "skills": ["release-notes"]})
    in_use = api.delete("/api/v1/skills/release-notes")
    unknown = api.post(
        "/api/v1/runs", json={"task": "t", "provider_id": provider, "skills": ["nope"]}
    )

    run = api.post(
        "/api/v1/runs",
        json={
            "task": "t",
            "provider_id": provider,
            "agent_id": coder["id"],
            "skills": ["house-style"],
            "workspace": str(tmp_path),
        },
    ).json()
    done = _wait(api, run["id"])

    assert in_use.status_code == 409 and unknown.status_code == 404
    assert done["skills"] == ["house-style"]
    assert "Use tabs." in world.prompts[-1], "task skills are pasted in full"
    assert "release-notes: How to write notes" in world.prompts[-1]
    assert "Be brief." not in world.prompts[-1], "agent skills load on demand"
    assert "read_skill" in world.tools[-1]


def test_parallel_branches_queue_their_approvals(settings: Settings, tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        if any(m["role"] == "tool" for m in messages):
            return _reply("done")
        name = "a.txt" if "Your job in this team: Build A" in messages[0]["content"] else "b.txt"
        call = {
            "id": name,
            "type": "function",
            "function": {
                "name": "write_file",
                "arguments": json.dumps({"path": name, "content": "x"}),
            },
        }
        message = {"content": "", "tool_calls": [call]}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with TestClient(create_app(settings, http)) as api:
        coder = _agents(api)["executor"]["id"]
        flow = api.post(
            "/api/v1/workflows",
            json={
                "name": "Side by side",
                "nodes": [
                    {"id": "a", "agent_id": coder, "job": "Build A"},
                    {"id": "b", "agent_id": coder, "job": "Build B"},
                ],
                "edges": [],
            },
        ).json()
        run = api.post(
            "/api/v1/runs",
            json={
                "task": "t",
                "provider_id": _provider(api),
                "mode": "team",
                "workflow_id": flow["id"],
                "workspace": str(tmp_path),
            },
        ).json()

        deadline = time.monotonic() + POLL_S
        pending: list[dict[str, Any]] = []
        while len(pending) < 2 and time.monotonic() < deadline:
            pending = api.get("/api/v1/approvals", params={"status": "pending"}).json()
            time.sleep(0.02)
        assert len(pending) == 2, "both branches asked while running at the same time"
        # RunManager saves each approval before emitting its agent context.
        # Wait for both event writes, which can lag behind the approvals on PostgreSQL.
        requested: set[str] = set()
        expected = {item["id"] for item in pending}
        while time.monotonic() < deadline:
            events = api.get(f"/api/v1/runs/{run['id']}/events.json").json()
            requested = {
                e["data"]["approval_id"] for e in events if e["type"] == "approval.requested"
            }
            if requested == expected:
                break
            time.sleep(0.02)
        assert requested == expected
        inbox = api.get("/api/v1/approvals/inbox").json()
        assert sorted(i["agent_name"] for i in inbox) == ["Coder", "Coder 2"]

        api.post(f"/api/v1/approvals/{pending[0]['id']}", json={"decision": "approve"})
        time.sleep(0.2)
        status = api.get(f"/api/v1/runs/{run['id']}").json()["status"]
        assert status == "awaiting_approval", "one approval is still open"
        api.post(f"/api/v1/approvals/{pending[1]['id']}", json={"decision": "approve"})
        assert _wait(api, run["id"])["status"] == "completed"

        events = api.get(f"/api/v1/runs/{run['id']}/events.json").json()
        askers = {e["data"]["agent_name"] for e in events if e["type"] == "approval.requested"}
        assert askers == {"Coder", "Coder 2"}
        assert (tmp_path / "a.txt").exists() and (tmp_path / "b.txt").exists()
