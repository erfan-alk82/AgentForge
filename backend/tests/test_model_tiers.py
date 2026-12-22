"""Model tiers: agents name a tier, the project decides which model that is (ADR 0024)."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient


def _provider(client: TestClient, name: str) -> str:
    created = client.post(
        "/api/v1/providers",
        json={
            "name": name,
            "kind": "openai_compatible",
            "model": "m",
            "base_url": "http://localhost:1/v1",
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _agent(client: TestClient, tier: str) -> dict[str, Any]:
    created = client.post(
        "/api/v1/agents", json={"name": "Tiered", "role": "executor", "tier": tier}
    )
    assert created.status_code == 201, created.text
    return created.json()


def _map(client: TestClient, mapping: dict[str, str]) -> None:
    project = next(p for p in client.get("/api/v1/projects").json() if p["current"])
    saved = client.patch(f"/api/v1/projects/{project['id']}", json={"tier_providers": mapping})
    assert saved.status_code == 200, saved.text
    assert saved.json()["tier_providers"] == mapping


def _run(client: TestClient, agent_id: str, default: str) -> dict[str, Any]:
    started = client.post(
        "/api/v1/runs", json={"task": "Say hello.", "provider_id": default, "agent_id": agent_id}
    )
    assert started.status_code == 201, started.text
    return started.json()["agents"][0]


def test_the_mapping_alone_changes_which_model_serves_a_tier(client: TestClient) -> None:
    default, first, second = (_provider(client, name) for name in ("Default", "First", "Second"))
    agent = _agent(client, "economy")
    assert agent["tier"] == "economy"

    _map(client, {"economy": first})
    used = _run(client, agent["id"], default)
    assert used["provider_id"] == first
    assert used["selection"] == "economy tier: First, set for this project"

    _map(client, {"economy": second})
    assert _run(client, agent["id"], default)["provider_id"] == second
    saved = {a["id"]: a for a in client.get("/api/v1/agents").json()}
    assert saved[agent["id"]]["tier"] == "economy"


def test_a_tier_cannot_point_at_an_unknown_provider(client: TestClient) -> None:
    project = next(p for p in client.get("/api/v1/projects").json() if p["current"])
    refused = client.patch(
        f"/api/v1/projects/{project['id']}", json={"tier_providers": {"strong": "nope"}}
    )
    assert refused.status_code == 404
    unknown_tier = client.patch(
        f"/api/v1/projects/{project['id']}", json={"tier_providers": {"huge": "nope"}}
    )
    assert unknown_tier.status_code == 422
