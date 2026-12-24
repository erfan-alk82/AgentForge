"""Model tiers: agents name a tier, the project decides which model that is (ADR 0024)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.errors import AppError
from agentforge.models import RunMode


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


LOCAL = "http://localhost:1/v1"
REMOTE = "https://cloud.test/v1"


def _at(client: TestClient, name: str, base_url: str, **extra: Any) -> str:
    created = client.post(
        "/api/v1/providers",
        json={
            "name": name,
            "kind": "openai_compatible",
            "model": "m",
            "base_url": base_url,
            "capabilities": {"input_price": 0, "output_price": 0},
            **extra,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _local_only_agent(client: TestClient, tier: str, **extra: Any) -> str:
    created = client.post(
        "/api/v1/agents",
        json={
            "name": "Private",
            "role": "executor",
            "tier": tier,
            "requirements": {"local_only": True},
            **extra,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


@pytest.mark.parametrize("tier", ["local", "economy"])
def test_a_remote_mapping_never_wins_over_local_only(client: TestClient, tier: str) -> None:
    cloud, here = _at(client, "Cloud", REMOTE), _at(client, "Here", LOCAL)
    _map(client, {tier: cloud})

    used = _run(client, _local_only_agent(client, tier), cloud)

    assert used["provider_id"] == here
    assert "Cloud, set for this project, isn't local." in used["selection"]


def test_the_local_tier_stays_local_for_any_agent(client: TestClient) -> None:
    cloud, here = _at(client, "Cloud", REMOTE), _at(client, "Here", LOCAL)
    _map(client, {"local": cloud})

    assert _run(client, _agent(client, "local")["id"], cloud)["provider_id"] == here


def test_a_local_only_task_is_refused_when_no_local_model_meets_the_tier(
    client: TestClient,
) -> None:
    cloud = _at(client, "Cloud", REMOTE)
    _map(client, {"economy": cloud})

    started = client.post(
        "/api/v1/runs",
        json={
            "task": "Say hello.",
            "provider_id": cloud,
            "agent_id": _local_only_agent(client, "economy"),
        },
    )

    assert started.status_code == 400, started.text
    assert started.json()["error"]["code"] == "no_matching_model"


def test_an_unmet_routed_tier_does_not_keep_a_remote_model(client: TestClient) -> None:
    cloud = _at(client, "Cloud", REMOTE)
    # Pinned to a remote provider, so only the check on the routed tier can stop it.
    agent_id = _local_only_agent(client, "default", provider_id=cloud)
    agents = client.app.state.services.agents  # type: ignore[attr-defined]

    async def route() -> None:
        lineup = await agents.resolve(RunMode.SINGLE, cloud, agent_id, None)
        await agents.retier(lineup, "economy", cloud)

    assert client.portal is not None
    with pytest.raises(AppError, match="local only"):
        client.portal.call(route)
