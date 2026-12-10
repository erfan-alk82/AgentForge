"""Capability-aware model selection: rules, preference, errors and the run timeline."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.errors import AppError
from agentforge.model_selection import describe, select, unmet
from agentforge.models import ModelCapabilities, ModelRequirements, ProviderKind, ProviderRecord
from agentforge.provider_registry import ResolvedCapabilities, registry


def _record(name: str, base_url: str, model: str, **caps: Any) -> ProviderRecord:
    return ProviderRecord(
        id=name,
        name=name,
        kind=ProviderKind.OPENAI_COMPATIBLE,
        base_url=base_url,
        model=model,
        api_key_ref=None,
        created_at=datetime.now(UTC),
        capabilities=ModelCapabilities(**caps),
    )


def _caps(p: ProviderRecord) -> ResolvedCapabilities:
    return registry().resolve(p.kind, p.base_url, p.model, p.capabilities)


CHEAP = _record(
    "Cheap", "https://cheap.test/v1", "c", tool_calling=True, context_window=32_000, input_price=0.2
)
BIG = _record(
    "Big", "https://big.test/v1", "b", tool_calling=True, context_window=1_000_000, input_price=3
)
LOCAL = _record("Local", "http://localhost:11434/v1", "llama3", context_window=8192)
UNKNOWN = _record("Unknown", "https://unknown.test/v1", "mystery")


def test_unknown_capabilities_never_count_as_met() -> None:
    req = ModelRequirements(tool_calling=True, min_context=16_000, max_input_price=1)
    assert unmet(req, _caps(UNKNOWN)) == [
        "tool calling unknown",
        "context window unknown",
        "price unknown",
    ]
    assert unmet(req, _caps(LOCAL)) == ["tool calling unknown", "context 8K"]
    assert unmet(ModelRequirements(local_only=True), _caps(CHEAP)) == ["not local"]
    assert unmet(req, _caps(CHEAP)) == []
    assert describe(req) == "tool calling, ≥16K context, input ≤ $1/1M tokens"


def test_prefers_the_tasks_model_then_the_cheapest() -> None:
    providers = [BIG, CHEAP, UNKNOWN]
    req = ModelRequirements(tool_calling=True)

    kept = select("Coder", req, providers, BIG.id, _caps)
    assert kept.provider is BIG and "task's model b meets tool calling" in kept.reason

    picked = select("Coder", req, providers, UNKNOWN.id, _caps)
    assert picked.provider is CHEAP
    assert picked.reason.startswith("Cheapest of 2 providers that meet tool calling")
    assert "task's model doesn't (tool calling unknown)" in picked.reason

    big_context = select(
        "Coder", ModelRequirements(min_context=200_000), providers, CHEAP.id, _caps
    )
    assert big_context.provider is BIG


def test_no_match_explains_each_provider() -> None:
    with pytest.raises(AppError) as error:
        select(
            "Coder",
            ModelRequirements(local_only=True, tool_calling=True),
            [CHEAP, LOCAL],
            CHEAP.id,
            _caps,
        )
    assert error.value.code == "no_matching_model"
    assert "Cheap: not local" in error.value.message
    assert "Local: tool calling unknown" in error.value.message


# -- through the API: a run picks the provider and says why -------------------


@pytest.fixture
def api(settings: Settings) -> Iterator[tuple[TestClient, list[str]]]:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(200, json={"choices": [{"message": {"content": "done"}}]})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, http)) as client:
        yield client, hosts


def _provider(client: TestClient, name: str, base_url: str, **caps: Any) -> str:
    body = {
        "name": name,
        "kind": "openai_compatible",
        "base_url": base_url,
        "model": name,
        "capabilities": caps,
    }
    return client.post("/api/v1/providers", json=body).json()["id"]


def _wait(client: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        run = client.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in ("completed", "failed", "cancelled"):
            return run
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def test_run_uses_the_selected_provider_and_explains_it(
    api: tuple[TestClient, list[str]], tmp_path: Path
) -> None:
    client, hosts = api
    remote = _provider(client, "remote", "https://remote.test/v1", tool_calling=True)
    local = _provider(client, "local", "http://localhost:9/v1", tool_calling=True)
    agent = client.post(
        "/api/v1/agents",
        json={"name": "Private coder", "role": "executor", "requirements": {"local_only": True}},
    ).json()
    assert agent["requirements"]["local_only"] is True

    run = client.post(
        "/api/v1/runs",
        json={
            "task": "t",
            "provider_id": remote,
            "agent_id": agent["id"],
            "workspace": str(tmp_path),
        },
    ).json()
    finished = _wait(client, run["id"])

    assert finished["status"] == "completed"
    assert finished["agents"][0]["provider_id"] == local
    assert finished["agents"][0]["selection"].startswith("Only provider that meets local only")
    assert hosts and set(hosts) == {"localhost"}
    events = client.get(f"/api/v1/runs/{run['id']}/events.json").json()
    types = [e["type"] for e in events]
    assert types.index("model.selected") == types.index("run.started") + 1
    selected = next(e["data"] for e in events if e["type"] == "model.selected")
    assert selected["agent_name"] == "Private coder" and selected["provider_name"] == "local"
    assert "not local" in selected["reason"]


def test_run_fails_fast_when_no_provider_qualifies(
    api: tuple[TestClient, list[str]], tmp_path: Path
) -> None:
    client, hosts = api
    remote = _provider(client, "remote", "https://remote.test/v1")
    agent = client.post(
        "/api/v1/agents",
        json={"name": "Needs tools", "role": "executor", "requirements": {"tool_calling": True}},
    ).json()

    response = client.post(
        "/api/v1/runs",
        json={
            "task": "t",
            "provider_id": remote,
            "agent_id": agent["id"],
            "workspace": str(tmp_path),
        },
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "no_matching_model"
    assert hosts == []


def test_requirements_are_validated_and_stored(api: tuple[TestClient, list[str]]) -> None:
    client, _ = api
    bad = client.post(
        "/api/v1/agents",
        json={
            "name": "x",
            "role": "executor",
            "requirements": {"min_context": 10, "max_input_price": -1},
        },
    )
    assert bad.status_code == 422
    created = client.post(
        "/api/v1/agents",
        json={"name": "y", "role": "executor", "requirements": {"min_context": 128000}},
    ).json()
    stored = next(a for a in client.get("/api/v1/agents").json() if a["id"] == created["id"])
    assert stored["requirements"] == {
        "tool_calling": False,
        "min_context": 128000,
        "max_input_price": None,
        "local_only": False,
    }
    assert json.loads(json.dumps(stored))  # plain JSON round-trip
