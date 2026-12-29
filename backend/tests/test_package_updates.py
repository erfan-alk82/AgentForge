"""Updating packages without losing edits, importing a part, tests and copies (#197)."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings

AGENT = {"name": "Writer", "role": "executor", "instructions": "Write.", "tools": ["read_file"]}
MANIFEST: dict[str, Any] = {
    "format": "agentforge-package/v1",
    "name": "writing",
    "version": "1.0.0",
    "agents": [
        {"key": "writer", **AGENT, "skills": ["style"]},
        {"key": "critic", **AGENT, "name": "Critic", "role": "reviewer"},
    ],
    "skills": [{"key": "style", "name": "Style", "body": "Be brief."}],
    "workflows": [
        {"key": "flow", "name": "Draft", "nodes": [{"id": "one", "agent": "writer"}]},
    ],
}


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def _v2() -> dict[str, Any]:
    manifest = copy.deepcopy(MANIFEST)
    manifest["version"] = "2.0.0"
    manifest["agents"][0]["instructions"] = "Write better."
    manifest["agents"][0]["tools"] = ["read_file", "run_command"]
    return manifest


def _preview(api: TestClient, manifest: dict[str, Any]) -> dict[str, Any]:
    response = api.post("/api/v1/packages/preview", json={"document": json.dumps(manifest)})
    assert response.status_code == 200, response.text
    return response.json()


def _install(api: TestClient, manifest: dict[str, Any], **options: Any) -> Any:
    seen = _preview(api, manifest)
    body = {"document": seen["document"], "digest": seen["package"]["digest"], **options}
    return api.post("/api/v1/packages", json=body)


def _agents(api: TestClient, name: str) -> list[dict[str, Any]]:
    return [a for a in api.get("/api/v1/agents").json() if a["name"] == name]


def _edit(api: TestClient, name: str, **changes: Any) -> dict[str, Any]:
    [agent] = _agents(api, name)
    response = api.put(f"/api/v1/agents/{agent['id']}", json={**agent, **changes})
    assert response.status_code == 200, response.text
    return response.json()


def test_an_update_says_what_changes_and_marks_edits(api: TestClient) -> None:
    assert _install(api, MANIFEST).status_code == 201
    _edit(api, "Writer", instructions="My own words.")

    changes = {c["key"]: c for c in _preview(api, _v2())["installed"]["agents"]}

    assert changes["writer"]["edited"] and changes["writer"]["added_tools"] == ["run_command"]
    assert "instructions" in changes["writer"]["fields"]
    assert changes["critic"]["status"] == "unchanged" and not changes["critic"]["edited"]


def test_edits_are_never_overwritten_without_asking(api: TestClient) -> None:
    _install(api, MANIFEST)
    _edit(api, "Writer", instructions="My own words.")

    refused = _install(api, _v2())

    assert refused.status_code == 409 and refused.json()["error"]["code"] == "package_edits"
    assert _agents(api, "Writer")[0]["instructions"] == "My own words."


@pytest.mark.parametrize(
    ("choice", "instructions"),
    [
        ("keep", ["My own words."]),
        ("theirs", ["Write better."]),
        ("both", ["My own words.", "Write better."]),
    ],
)
def test_each_choice(api: TestClient, choice: str, instructions: list[str]) -> None:
    _install(api, MANIFEST)
    _edit(api, "Writer", instructions="My own words.")

    response = _install(api, _v2(), agent_choices={"writer": choice})

    assert response.status_code == 201, response.text
    assert sorted(a["instructions"] for a in _agents(api, "Writer")) == sorted(instructions)


def test_importing_one_workflow_brings_its_agents_only(api: TestClient) -> None:
    response = _install(api, MANIFEST, agents=[], workflows=["flow"])

    assert response.status_code == 201, response.text
    assert _agents(api, "Writer") and not _agents(api, "Critic")
    flow = next(w for w in api.get("/api/v1/workflows").json() if w["name"] == "Draft")
    assert flow["nodes"][0]["agent_id"] == _agents(api, "Writer")[0]["id"]


def test_going_back_to_the_earlier_version(api: TestClient) -> None:
    _install(api, MANIFEST)
    _install(api, _v2())
    assert api.get("/api/v1/packages").json()[0]["has_previous"]

    document = api.get("/api/v1/packages/writing/previous").json()["document"]
    assert _install(api, json.loads(document)).status_code == 201

    assert _agents(api, "Writer")[0]["instructions"] == "Write."


def test_an_agents_tests_travel_with_it(api: TestClient) -> None:
    _install(api, MANIFEST)
    [writer] = _agents(api, "Writer")
    url = f"/api/v1/agents/{writer['id']}/evals"
    case = {"name": "brief", "prompt": "Say hi", "expect": ["hi"], "reject": []}
    assert api.put(url, json={"cases": [case]}).status_code == 200

    exported = api.post("/api/v1/packages/export", json={"name": "w", "agent_ids": [writer["id"]]})
    copied = api.post(f"/api/v1/agents/{writer['id']}/duplicate").json()

    assert json.loads(exported.json()["document"])["agents"][0]["evals"] == [case]
    assert copied["name"] == "Writer (copy)"
    assert api.get(f"/api/v1/agents/{copied['id']}/evals").json()["cases"] == [case]


def test_updates_are_only_looked_for_with_a_source(api: TestClient) -> None:
    _install(api, MANIFEST)

    response = api.post("/api/v1/packages/writing/check-update")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "package_no_source"
