"""The product owner (#74): every task of the project goes through it."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from agentforge.packages import Manifest
from agentforge.product_owner import JOB_PREFIX

PACKAGE = Path(__file__).parents[2] / "packages" / "product-owner.agentpkg.json"


def _add_owner(client: TestClient) -> str:
    added = client.post("/api/v1/agents/templates/product-owner").json()
    agent_id = added["agent"]["id"]
    response = client.patch(
        "/api/v1/projects/default",
        json={"product_owner_agent_id": agent_id, "po_instructions": "Ship small."},
    )
    assert response.status_code == 200, response.text
    assert response.json()["product_owner_agent_id"] == agent_id
    return agent_id


def test_the_package_is_valid() -> None:
    manifest = Manifest.model_validate(json.loads(PACKAGE.read_text(encoding="utf-8")))
    assert [a.key for a in manifest.agents] == ["product-owner"]


def test_a_single_task_goes_through_the_product_owner(client: TestClient) -> None:
    provider = client.post(
        "/api/v1/providers",
        json={
            "name": "local",
            "kind": "openai_compatible",
            "model": "m",
            "base_url": "http://localhost:1/v1",
        },
    ).json()
    agent_id = _add_owner(client)

    run = client.post(
        "/api/v1/runs", json={"task": "Add a page", "provider_id": provider["id"]}
    ).json()

    assert run["mode"] == "team"
    assert [a["role"] for a in run["agents"]] == ["planner", "executor", "reviewer"]
    assert [a["agent_id"] for a in run["agents"]][0::2] == [agent_id, agent_id]
    assert run["agents"][0]["job"].startswith(JOB_PREFIX)
    assert "Ship small." in run["agents"][0]["job"]


def test_the_product_owner_cannot_be_deleted_until_replaced(client: TestClient) -> None:
    agent_id = _add_owner(client)
    assert client.delete(f"/api/v1/agents/{agent_id}").status_code == 409

    client.patch("/api/v1/projects/default", json={"product_owner_agent_id": None})
    assert client.delete(f"/api/v1/agents/{agent_id}").status_code == 204
