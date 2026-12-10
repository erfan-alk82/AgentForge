"""Free-tier quotas: telling quotas from brief rate limits, and falling back."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.providers.base import rate_limit_error

DONE = {"choices": [{"message": {"content": "Done."}}]}
NO_CREDIT = {
    "error": {
        "message": "You exceeded your current quota, please check your plan and billing details.",
        "type": "insufficient_quota",
        "code": "insufficient_quota",
    }
}
GEMINI_DAILY = {
    "error": {
        "code": 429,
        "message": "You exceeded your current quota.",
        "status": "RESOURCE_EXHAUSTED",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}],
            },
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "41s"},
        ],
    }
}


def _429(body: dict[str, Any], **headers: str) -> httpx.Response:
    return httpx.Response(429, json=body, headers=headers)


def test_brief_rate_limit_is_retried_and_names_the_limit() -> None:
    headers = {
        "retry-after": "7",
        "x-ratelimit-remaining-requests": "0",
        "x-ratelimit-reset-requests": "6.5s",
    }
    response = _429({"error": {"message": "Rate limit reached for requests per min."}}, **headers)
    error = rate_limit_error(response, "Rate limit reached.")
    assert error.code == "provider_rate_limited"
    assert error.retryable and error.retry_after_s == 7
    assert error.quota == "requests"
    assert "Resets in 6.5s" in error.message


@pytest.mark.parametrize(
    ("response", "quota", "hint"),
    [
        (_429(NO_CREDIT), "account credit (insufficient_quota)", ""),
        (_429(GEMINI_DAILY), "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "41 s"),
        (
            _429({"error": {"message": "Too many tokens"}}, **{"retry-after": "3600"}),
            None,
            "60 min",
        ),
    ],
)
def test_used_up_quota_is_not_retried(
    response: httpx.Response, quota: str | None, hint: str
) -> None:
    error = rate_limit_error(response, "")
    assert error.code == "provider_quota"
    assert not error.retryable
    assert error.quota == quota
    assert hint in error.message
    assert "Free tiers and their limits can change" in error.message


@pytest.fixture
def api(settings: Settings) -> Iterator[tuple[TestClient, list[str]]]:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "free.test":
            return _429(NO_CREDIT)
        if request.url.host == "broke.test":
            return httpx.Response(402, json={"error": {"message": "No credit."}})
        return httpx.Response(200, json=DONE)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, http)) as client:
        yield client, hosts


def _provider(client: TestClient, host: str, **extra: Any) -> dict[str, Any]:
    body = {"name": host, "kind": "openai_compatible", "base_url": f"https://{host}/v1"}
    response = client.post("/api/v1/providers", json={**body, "model": "m", **extra})
    assert response.status_code == 201, response.text
    return response.json()


def _run(client: TestClient, provider_id: str, workspace: Path) -> dict[str, Any]:
    run = client.post(
        "/api/v1/runs",
        json={"task": "say done", "provider_id": provider_id, "workspace": str(workspace)},
    ).json()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = client.get(f"/api/v1/runs/{run['id']}").json()
        if current["status"] in ("completed", "failed", "cancelled"):
            return current
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def _events(client: TestClient, run_id: str, kind: str) -> list[dict[str, Any]]:
    events = client.get(f"/api/v1/runs/{run_id}/events.json").json()
    return [event["data"] for event in events if event["type"] == kind]


def test_task_switches_along_the_fallback_chain(
    api: tuple[TestClient, list[str]], tmp_path: Path
) -> None:
    client, hosts = api
    local = _provider(client, "local.test")
    broke = _provider(client, "broke.test", fallback_provider_id=local["id"])
    free = _provider(client, "free.test", fallback_provider_id=broke["id"])
    assert free["fallback_provider_id"] == broke["id"]

    run = _run(client, free["id"], tmp_path)

    assert run["status"] == "completed", run["error"]
    assert hosts == ["free.test", "broke.test", "local.test"]  # quota errors aren't retried
    switches = _events(client, run["id"], "provider.fallback")
    assert [(s["from_provider"], s["provider_name"]) for s in switches] == [
        ("free.test", "broke.test"),
        ("broke.test", "local.test"),
    ]
    assert switches[0]["reason"] == "quota used up: account credit (insufficient_quota)"
    assert switches[1]["reason"] == "no credit (402)"


def test_without_a_fallback_the_task_says_which_quota_ran_out(
    api: tuple[TestClient, list[str]], tmp_path: Path
) -> None:
    client, _ = api
    free = _provider(client, "free.test")

    run = _run(client, free["id"], tmp_path)

    assert run["status"] == "failed"
    assert "Quota used up (429): account credit (insufficient_quota)" in run["error"]


def test_fallback_is_validated_and_cleared_on_delete(api: tuple[TestClient, list[str]]) -> None:
    client, _ = api
    local = _provider(client, "local.test")
    free = _provider(client, "free.test", fallback_provider_id=local["id"])
    body = {k: free[k] for k in ("name", "kind", "base_url", "model")}

    itself = client.put(
        f"/api/v1/providers/{free['id']}", json={**body, "fallback_provider_id": free["id"]}
    )
    missing = client.post("/api/v1/providers", json={**body, "fallback_provider_id": "nope"})
    assert itself.status_code == missing.status_code == 400
    assert itself.json()["error"]["code"] == "invalid_fallback"

    assert client.delete(f"/api/v1/providers/{local['id']}").status_code == 204
    assert client.get("/api/v1/providers").json()[0]["fallback_provider_id"] is None
