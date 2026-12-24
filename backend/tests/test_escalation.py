"""Work that fails verification moves up a model tier (ADR 0027)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge import budgets, tiers
from agentforge.agent.checks import Checks, VerificationError
from agentforge.agent.escalation import TierLadder
from agentforge.agent.loop import AgentLoop, Decision
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent.workspace import Workspace
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.models import ProviderKind, ProviderRecord, utcnow
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec

# Passes once a file called `ok` exists in the workspace.
CHECK = "python -c \"import os, sys; sys.exit(not os.path.exists('ok'))\""
AUTO = {"files": "auto", "commands": "auto"}


def test_nothing_is_above_local_or_the_default_model() -> None:
    assert tiers.above("local") == []
    assert tiers.above("default") == []
    assert tiers.above("economy") == ["mid", "strong"]
    assert tiers.above("strong") == []


# -- the loop --------------------------------------------------------------


def _record(name: str) -> ProviderRecord:
    now = utcnow()
    return ProviderRecord(
        id=name,
        name=name,
        kind=ProviderKind.OPENAI_COMPATIBLE,
        base_url="http://localhost/v1",
        model=f"{name}-model",
        api_key=None,
        created_at=now,
        updated_at=now,
    )


class Model:
    """Writes a file on its first turn if asked to, then keeps saying it is done."""

    def __init__(self, name: str, writes: str | None = None) -> None:
        self.record = _record(name)
        self.calls = 0
        self._writes = writes

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        self.calls += 1
        if self._writes and self.calls == 1:
            args = {"path": self._writes, "content": "x"}
            return AssistantTurn("", (ToolCall(f"{self.record.id}-1", "write_file", args),))
        return AssistantTurn("Done.")


def _loop(
    tmp_path: Path, ladder: TierLadder, events: list[Any], *, approve_checks: bool = True
) -> AgentLoop:
    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append((kind, data))

    async def approve(call: ToolCall) -> Decision:
        return Decision(call.name != "run_command" or approve_checks)

    async def check(workspace: Workspace, _args: dict[str, Any]) -> str:
        return f"Exit code: {0 if (workspace.root / 'ok').exists() else 1}\noutput"

    workspace = Workspace(tmp_path, max_output_chars=1000, command_timeout_s=10)
    checks = Checks((("test", "the tests"),), replace(TOOLS_BY_NAME["run_command"], handler=check))
    return AgentLoop(
        ladder,
        workspace,
        emit=emit,
        request_approval=approve,
        max_steps=12,
        tools=(TOOLS_BY_NAME["write_file"], TOOLS_BY_NAME["run_command"]),
        checks=checks,
        ladder=ladder,
    )


def _ladder(first: Model, above: list[tuple[str, Model]]) -> TierLadder:
    rest = list(above)
    models = {model.record.id: model for _, model in above}

    async def find(_tier: str, _tried: frozenset[str]) -> Any:
        if not rest:
            return None
        tier, model = rest.pop(0)
        return tier, model.record

    return TierLadder("Coder", "economy", first, find, lambda record: models[record.id])


def _kinds(events: list[Any]) -> list[str]:
    return [k for k, _ in events if k in ("escalation.retry", "model.escalated")]


@pytest.mark.anyio
async def test_the_second_failure_moves_the_work_to_the_next_tier(tmp_path: Path) -> None:
    cheap, better = Model("cheap", writes="a.txt"), Model("better", writes="ok")
    events: list[Any] = []
    ladder = _ladder(cheap, [("mid", better)])

    assert await _loop(tmp_path, ladder, events).run("change it") == "Done."

    assert _kinds(events) == ["escalation.retry", "model.escalated"]
    moved = next(d for k, d in events if k == "model.escalated")
    assert (moved["from_tier"], moved["tier"]) == ("economy", "mid")
    assert (moved["from_provider"], moved["model"]) == ("cheap", "better-model")
    assert moved["reason"] == "Failed verification 2 times. The test command `the tests` failed"
    assert cheap.calls == 3  # the change, then the two checks that failed
    assert ladder.rung.tier == "mid"


@pytest.mark.anyio
async def test_the_top_of_the_ladder_still_gives_up(tmp_path: Path) -> None:
    cheap, better = Model("cheap", writes="a.txt"), Model("better")
    events: list[Any] = []

    with pytest.raises(VerificationError):
        await _loop(tmp_path, _ladder(cheap, [("mid", better)]), events).run("change it")

    assert _kinds(events) == [
        "escalation.retry",
        "model.escalated",
        "escalation.retry",
        "escalation.retry",
    ]
    assert better.calls == 3


@pytest.mark.anyio
async def test_a_refused_check_does_not_escalate(tmp_path: Path) -> None:
    cheap, better = Model("cheap", writes="a.txt"), Model("better")
    events: list[Any] = []
    loop = _loop(tmp_path, _ladder(cheap, [("mid", better)]), events, approve_checks=False)

    with pytest.raises(VerificationError):
        await loop.run("change it")

    assert better.calls == 0
    assert "model.escalated" not in _kinds(events)


# -- whole runs ------------------------------------------------------------


@pytest.fixture
def api(settings: Settings) -> Iterator[tuple[TestClient, list[str]]]:
    """Fake model servers. `mid.test` writes the file that makes the check pass."""
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        hosts.append(host)
        messages = json.loads(request.content)["messages"]
        path = "ok" if host == "mid.test" else "a.txt"
        # One change per model, then "done" whatever the checks say.
        message: dict[str, Any] = {"content": "Done."}
        first = hosts.count(host) == 1 and messages[-1]["role"] != "tool"
        if first:
            call = {
                "id": f"c{len(hosts)}",
                "type": "function",
                "function": {
                    "name": "write_file",
                    "arguments": json.dumps({"path": path, "content": "x"}),
                },
            }
            message = {"content": "", "tool_calls": [call]}
        usage = {"prompt_tokens": 6, "completion_tokens": 5}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": usage})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, http)) as client:
        yield client, hosts


def _provider(client: TestClient, base_url: str, **extra: Any) -> str:
    body = {
        "name": base_url.split("//")[1].split("/")[0],
        "kind": "openai_compatible",
        "base_url": base_url,
        "model": "m",
        **extra,
    }
    response = client.post("/api/v1/providers", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _project(client: TestClient, mapping: dict[str, str]) -> None:
    project = next(p for p in client.get("/api/v1/projects").json() if p["current"])
    saved = client.patch(
        f"/api/v1/projects/{project['id']}",
        json={"tier_providers": mapping, "test_command": CHECK},
    )
    assert saved.status_code == 200, saved.text


def _agent(client: TestClient, tier: str, **extra: Any) -> str:
    created = client.post(
        "/api/v1/agents",
        json={
            "name": "Tiered",
            "role": "executor",
            "tier": tier,
            "tools": ["write_file", "run_command"],
            **extra,
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def _run(
    client: TestClient, provider_id: str, agent_id: str | None, workspace: Path
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    started = client.post(
        "/api/v1/runs",
        json={
            "task": "change it",
            "provider_id": provider_id,
            "agent_id": agent_id,
            "workspace": str(workspace),
            "permissions": AUTO,
        },
    )
    assert started.status_code == 201, started.text
    url = f"/api/v1/runs/{started.json()['id']}"
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        events = client.get(f"{url}/events.json").json()
        if any(e["type"] in ("run.completed", "run.failed") for e in events):
            return client.get(url).json(), events
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_a_run_moves_up_and_the_spend_keeps_counting(
    api: tuple[TestClient, list[str]], tmp_path: Path
) -> None:
    client, hosts = api
    cheap = _provider(client, "https://cheap.test/v1")
    mid = _provider(client, "https://mid.test/v1")
    _project(client, {"economy": cheap, "mid": mid})

    run, events = _run(client, cheap, _agent(client, "economy"), tmp_path)

    assert run["status"] == "completed", run["error"]
    assert hosts == ["cheap.test"] * 3 + ["mid.test"] * 2
    moved = next(e["data"] for e in events if e["type"] == "model.escalated")
    assert (moved["from_tier"], moved["tier"]) == ("economy", "mid")
    assert moved["provider_name"] == "mid.test"
    assert run["input_tokens"] == 6 * len(hosts)
    report = client.get("/api/v1/monitoring/routing").json()
    rows = {row["tier"]: row for row in report["rows"]}
    assert (rows["economy"]["passed"], rows["economy"]["attempts"]) == (0, 2)
    assert (rows["mid"]["passed"], rows["mid"]["attempts"]) == (1, 1)
    assert rows["economy"]["input_tokens"] == 18
    assert report["totals"]["completed"] == 1


@pytest.mark.parametrize(
    ("tier", "requirements"), [("local", {}), ("economy", {"local_only": True})]
)
def test_local_work_never_moves_off_the_machine(
    api: tuple[TestClient, list[str]],
    tmp_path: Path,
    tier: str,
    requirements: dict[str, bool],
) -> None:
    client, hosts = api
    here = _provider(client, "http://localhost/v1")
    cloud = _provider(client, "https://mid.test/v1")
    _project(client, {"local": here, "economy": here, "mid": cloud, "strong": cloud})

    agent = _agent(client, tier, requirements=requirements)
    run, _ = _run(client, here, agent, tmp_path)

    assert run["status"] == "failed"
    assert set(hosts) == {"localhost"}


def test_a_used_up_budget_is_not_escalated_onto(
    api: tuple[TestClient, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(budgets, "CHARS_PER_TOKEN", 10**9)
    client, hosts = api
    cheap = _provider(client, "https://cheap.test/v1")
    spent = _provider(client, "https://spent.test/v1", limits={"tokens_per_day": 11})
    _project(client, {"economy": cheap, "mid": spent})
    # One trial prompt uses up the day's 11 tokens.
    first = client.post("/api/v1/agents/test", json={"provider_id": spent, "prompt": "hi"})
    assert first.status_code == 200, first.text
    hosts.clear()

    run, events = _run(client, cheap, _agent(client, "economy"), tmp_path)

    assert run["status"] == "failed"
    assert "spent.test" not in hosts
    assert not [e for e in events if e["type"] == "model.escalated"]
