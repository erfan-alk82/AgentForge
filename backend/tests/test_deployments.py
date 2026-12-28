"""Deploy after merge and rollback (#92): nothing runs without the owner unless they chose so."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.config import Settings

BASE = "/api/v1/projects/default"
SHA = "a" * 40


def _configure(client: TestClient, **config: Any) -> None:
    assert client.put(f"{BASE}/deploy", json=config).status_code == 200


def _merged(client: TestClient, settings: Settings, number: int = 7, sha: str = SHA) -> Any:
    settings.default_workspace.mkdir(parents=True, exist_ok=True)
    deployments = client.app.state.services.deployments  # type: ignore[attr-defined]

    async def go() -> Any:
        found = await deployments.on_merged(
            "default",
            repo="o/r",
            number=number,
            sha=sha,
            workspace=str(settings.default_workspace),
        )
        await deployments.idle()
        return found

    assert client.portal is not None
    return client.portal.call(go)


def _records(client: TestClient) -> list[dict[str, Any]]:
    return client.get(f"{BASE}/deployments").json()


def _wait(client: TestClient) -> None:
    assert client.portal is not None
    client.portal.call(client.app.state.services.deployments.idle)  # type: ignore[attr-defined]


def test_nothing_is_recorded_until_a_deploy_is_set_up(
    client: TestClient, settings: Settings
) -> None:
    assert _merged(client, settings) is None
    assert _records(client) == []


def test_a_merge_waits_for_approval_then_runs_once(client: TestClient, settings: Settings) -> None:
    _configure(client, deploy_command="echo deployed")
    record = _merged(client, settings)
    assert record.status == "pending"
    assert _merged(client, settings) is None  # reported twice, recorded once

    approve = f"{BASE}/deployments/{record.id}/approve"
    assert client.post(approve).status_code == 200
    _wait(client)

    [done] = _records(client)
    assert done["status"] == "succeeded" and "deployed" in done["output"]
    assert client.post(approve).status_code == 409


def test_a_changed_command_needs_a_new_approval(client: TestClient, settings: Settings) -> None:
    _configure(client, deploy_command="echo one")
    record = _merged(client, settings)
    _configure(client, deploy_command="echo two")

    response = client.post(f"{BASE}/deployments/{record.id}/approve")

    assert response.json()["error"]["code"] == "deploy_changed"


def test_automatic_deploys_are_the_owners_choice_and_can_be_rolled_back(
    client: TestClient, settings: Settings
) -> None:
    _configure(client, deploy_command="echo up", rollback_command="echo down", auto=True)
    _merged(client, settings, 1, "1" * 40)
    _merged(client, settings, 2, "2" * 40)

    rollback = client.post(f"{BASE}/deployments/rollback").json()
    assert rollback["status"] == "pending"
    assert rollback["sha"] == "1" * 40 and rollback["previous_sha"] == "2" * 40
    client.post(f"{BASE}/deployments/{rollback['id']}/approve")
    _wait(client)

    assert _records(client)[0]["status"] == "succeeded"


@pytest.mark.parametrize("url", ["http://hooks.example.com/x", "file:///etc/passwd", "nonsense"])
def test_only_https_webhooks_are_accepted(client: TestClient, url: str) -> None:
    assert client.put(f"{BASE}/deploy", json={"webhook": url}).status_code == 400


def test_the_webhook_address_is_never_returned(client: TestClient) -> None:
    _configure(client, webhook="https://hooks.example.com/token-in-path")

    shown = client.get(f"{BASE}/deploy")

    assert shown.json()["has_webhook"] is True
    assert "token-in-path" not in shown.text
