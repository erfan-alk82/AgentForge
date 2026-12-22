"""Per-provider budgets and request rates: enforcement, usage records and the API."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge import budgets
from agentforge.app import create_app
from agentforge.budgets import RateLimiter, estimate_tokens
from agentforge.config import Settings
from agentforge.providers.base import Message, ToolCall, ToolSpec

USAGE = {"prompt_tokens": 6, "completion_tokens": 5}  # 11 tokens per call


@pytest.mark.anyio
async def test_rate_limiter_waits_for_a_free_slot() -> None:
    now = [0.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(clock=lambda: now[0], sleep=sleep)
    assert await limiter.acquire("p", 2) == 0
    now[0] = 10.0
    assert await limiter.acquire("p", 2) == 0
    assert await limiter.acquire("p", 2) == pytest.approx(50.0)  # until the first start ages out
    assert slept == [pytest.approx(50.0)]
    assert await limiter.acquire("other", 2) == 0  # limits are per provider


@pytest.fixture
def api(settings: Settings) -> Iterator[tuple[TestClient, list[str]]]:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        call = {
            "id": f"c{len(hosts)}",
            "type": "function",
            "function": {"name": "list_directory", "arguments": json.dumps({"path": "."})},
        }
        # Always asks for another tool call, so only a budget ends the run.
        message = {"content": "", "tool_calls": [call]}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": USAGE})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, http)) as client:
        yield client, hosts


def _provider(client: TestClient, host: str, **extra: Any) -> dict[str, Any]:
    body = {
        "name": host,
        "kind": "openai_compatible",
        "base_url": f"https://{host}/v1",
        "model": "m",
        **extra,
    }
    response = client.post("/api/v1/providers", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _run(client: TestClient, provider_id: str, workspace: Path) -> dict[str, Any]:
    run = client.post(
        "/api/v1/runs",
        json={"task": "look around", "provider_id": provider_id, "workspace": str(workspace)},
    ).json()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = client.get(f"/api/v1/runs/{run['id']}").json()
        if current["status"] in ("completed", "failed", "cancelled"):
            return current
        time.sleep(0.02)
    raise AssertionError("run did not finish")


@pytest.fixture
def tiny_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every request look ~1 token, to test the stop after a reply on small numbers."""
    monkeypatch.setattr(budgets, "CHARS_PER_TOKEN", 10**9)


def _today(client: TestClient, provider_id: str) -> dict[str, Any]:
    body = client.get("/api/v1/monitoring/budgets").json()
    return next(p for p in body["providers"] if p["provider_id"] == provider_id)


def test_per_task_token_budget_stops_the_run(
    api: tuple[TestClient, list[str]], tmp_path: Path, tiny_requests: None
) -> None:
    client, hosts = api
    provider = _provider(client, "a.test", limits={"tokens_per_run": 20})

    run = _run(client, provider["id"], tmp_path)

    assert run["status"] == "failed"
    assert "a.test's per-task token budget is used up (22 of 20 tokens)" in run["error"]
    assert len(hosts) == 2  # the third call never left
    row = _today(client, provider["id"])
    assert row["today"] == {"requests": 2, "input_tokens": 12, "output_tokens": 10, "cost": 0.0}
    assert row["limits"]["tokens_per_run"] == 20


def test_daily_budget_carries_across_tasks(
    api: tuple[TestClient, list[str]], tmp_path: Path, tiny_requests: None
) -> None:
    client, hosts = api
    provider = _provider(client, "b.test", limits={"tokens_per_day": 30, "tokens_per_run": 11})
    first = _run(client, provider["id"], tmp_path)
    assert "per-task token budget" in first["error"]

    second = _run(client, provider["id"], tmp_path)
    assert "per-task token budget" in second["error"]  # 22 today, still under 30
    third = _run(client, provider["id"], tmp_path)

    assert "b.test's daily token budget is used up (33 of 30 tokens today)" in third["error"]
    assert "tomorrow (UTC)" in third["error"]
    assert len(hosts) == 3
    url = f"/api/v1/runs/{third['id']}/events.json"
    deadline = time.monotonic() + 5
    # The status is saved a moment before the closing event.
    while time.monotonic() < deadline:
        events = client.get(url).json()
        if any(e["type"] == "run.failed" for e in events):
            break
        time.sleep(0.02)
    assert [e["type"] for e in events if e["type"].startswith("run.")] == [
        "run.started",
        "run.failed",
    ]


def test_cost_budget_needs_prices_and_counts_cost(
    api: tuple[TestClient, list[str]], tmp_path: Path, tiny_requests: None
) -> None:
    client, _ = api
    unpriced = client.post(
        "/api/v1/providers",
        json={
            "name": "c",
            "kind": "openai_compatible",
            "base_url": "https://c.test/v1",
            "model": "m",
            "limits": {"cost_per_day": 1},
        },
    )
    assert unpriced.status_code == 400
    assert unpriced.json()["error"]["code"] == "price_unknown"

    priced = _provider(
        client,
        "d.test",
        capabilities={"input_price": 1000, "output_price": 2000},
        limits={"cost_per_run": 0.02},
    )
    run = _run(client, priced["id"], tmp_path)

    # Each call: 6 × $1000/1M + 5 × $2000/1M = $0.016.
    assert "per-task cost budget is used up (0.03 of 0.02 USD)" in run["error"]
    assert _today(client, priced["id"])["today"]["cost"] == pytest.approx(0.032)
    assert _today(client, priced["id"])["priced"] is True


def test_limits_are_validated_and_saved(api: tuple[TestClient, list[str]]) -> None:
    client, _ = api
    bad = client.post(
        "/api/v1/providers",
        json={
            "name": "x",
            "kind": "openai_compatible",
            "base_url": "https://x.test/v1",
            "model": "m",
            "limits": {"requests_per_minute": 0, "tokens_per_day": -5},
        },
    )
    assert bad.status_code == 422
    created = _provider(client, "e.test", limits={"requests_per_minute": 30})
    listed = next(p for p in client.get("/api/v1/providers").json() if p["id"] == created["id"])
    assert listed["limits"]["requests_per_minute"] == 30
    assert listed["limits"]["tokens_per_day"] is None


def test_estimate_counts_messages_tool_calls_and_tool_specs() -> None:
    call = ToolCall("1", "read_file", {"path": "a.py"})
    messages = [
        Message(role="user", content="x" * 400),
        Message(role="assistant", tool_calls=(call,)),
    ]
    spec = ToolSpec("read_file", "Read a file.", {"type": "object"})
    assert estimate_tokens(messages[:1], []) == 100
    assert estimate_tokens(messages, [spec]) > estimate_tokens(messages, []) > 100


def test_a_call_whose_input_would_pass_the_budget_is_not_sent(
    api: tuple[TestClient, list[str]], tmp_path: Path
) -> None:
    client, hosts = api
    # The real first request (system prompt + tool definitions) is far over 200 tokens.
    provider = _provider(client, "f.test", limits={"tokens_per_run": 200})

    run = _run(client, provider["id"], tmp_path)

    assert run["status"] == "failed"
    assert "f.test's per-task token budget would be passed by the next model call" in run["error"]
    assert "0 of 200 tokens used" in run["error"]
    assert hosts == []  # nothing was sent
