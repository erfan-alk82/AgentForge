"""Exporting workflows and agents, and installing the result elsewhere (#196)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings

KEY = "sk-test-" + "a1b2" * 8


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as client:
        yield client


def _agent(api: TestClient, name: str, **extra: Any) -> str:
    body = {"name": name, "role": "executor", "tools": ["read_file"], **extra}
    response = api.post("/api/v1/agents", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _workflow(api: TestClient) -> str:
    skill = api.post(
        "/api/v1/skills",
        json={"name": "House rules", "description": "How we review.", "body": "Be brief."},
    ).json()["id"]
    writer = _agent(
        api,
        "Writer",
        instructions="Write it.",
        skills=[skill],
        params={"temperature": 0.2},
    )
    body = {
        "name": "Write twice",
        "description": "Draft, then polish.",
        "delegation": False,
        # The same agent twice: it belongs in the package once.
        "nodes": [
            {"id": "Draft", "agent_id": writer, "job": "Draft it."},
            {"id": "polish", "agent_id": writer, "job": "Polish it."},
        ],
        "edges": [{"source": "Draft", "target": "polish"}],
    }
    response = api.post("/api/v1/workflows", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _export(api: TestClient, **body: Any) -> Any:
    return api.post("/api/v1/packages/export", json={"name": "writing", **body})


def test_a_workflow_installs_the_same_into_an_empty_installation(
    api: TestClient, settings: Settings, tmp_path: Path
) -> None:
    exported = _export(api, workflow_ids=[_workflow(api)], author="Example", license="MIT").json()
    assert exported["workflows"] == ["Write twice"]
    assert exported["agents"] == ["Writer"] and exported["skills"] == ["House rules"]

    with TestClient(create_app(replace(settings, data_dir=tmp_path / "other"))) as other:
        document = exported["document"]
        preview = other.post("/api/v1/packages/preview", json={"document": document}).json()
        installed = other.post(
            "/api/v1/packages",
            json={"document": document, "digest": preview["package"]["digest"]},
        )
        assert installed.status_code == 201, installed.text
        flow = next(f for f in other.get("/api/v1/workflows").json() if f["name"] == "Write twice")
        agents = {a["id"]: a for a in other.get("/api/v1/agents").json()}

    assert flow["delegation"] is False
    assert [n["job"] for n in flow["nodes"]] == ["Draft it.", "Polish it."]
    assert len({n["agent_id"] for n in flow["nodes"]}) == 1
    assert len(flow["edges"]) == 1
    writer = agents[flow["nodes"][0]["agent_id"]]
    assert writer["instructions"] == "Write it." and writer["tools"] == ["read_file"]
    assert writer["params"]["temperature"] == 0.2 and len(writer["skills"]) == 1


def test_no_provider_key_or_approval_setting_travels(api: TestClient) -> None:
    provider = api.post(
        "/api/v1/providers",
        json={
            "name": "Example",
            "kind": "openai_compatible",
            "base_url": "https://models.example.com/v1",
            "model": "example-model",
            "api_key": KEY,
        },
    ).json()["id"]
    agent = _agent(api, "Writer", provider_id=provider, fallback_provider_ids=[provider])

    document = _export(api, agent_ids=[agent]).json()["document"]

    assert KEY not in document and provider not in document
    [entry] = json.loads(document)["agents"]
    assert not {"provider_id", "fallback_provider_ids", "permissions", "tier"} & entry.keys()


def test_private_looking_text_is_pointed_out(api: TestClient) -> None:
    agent = _agent(
        api,
        "Leaky",
        instructions=f"Use api_key={KEY} at http://192.168.1.20 and C:\\Users\\someone\\notes",
    )

    warnings = _export(api, agent_ids=[agent]).json()["warnings"]

    assert {w["what"] for w in warnings} == {
        "something like a key or password",
        "a private address",
        "a path on this computer",
    }


def test_the_same_content_gives_the_same_file_and_readable_keys(api: TestClient) -> None:
    first, second = _agent(api, "Same name"), _agent(api, "Same name")

    one = _export(api, agent_ids=[first, second]).json()["document"]
    other = _export(api, agent_ids=[second, first]).json()["document"]

    assert one == other
    assert [a["key"] for a in json.loads(one)["agents"]] == ["same-name", "same-name-2"]


def test_nothing_chosen_is_refused(api: TestClient) -> None:
    response = _export(api)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "package_empty"
