"""End-to-end API flow: create run → approval → completion, with a mocked model."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings

POLL_TIMEOUT_S = 10.0


def _tool_call_reply() -> dict[str, Any]:
    call = {
        "id": "c1",
        "type": "function",
        "function": {
            "name": "write_file",
            "arguments": json.dumps({"path": "hello.txt", "content": "hi"}),
        },
    }
    return {"choices": [{"message": {"content": "Writing.", "tool_calls": [call]}}]}


def _final_reply() -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": "Created hello.txt."}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30},
    }


def _scripted_model() -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        has_tool_result = any(m["role"] == "tool" for m in messages)
        return httpx.Response(200, json=_final_reply() if has_tool_result else _tool_call_reply())

    return handler


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(_scripted_model()))
    with TestClient(create_app(settings, http)) as client:
        yield client


def _provider(api: TestClient) -> str:
    body = {
        "name": "Mock",
        "kind": "openai_compatible",
        "base_url": "http://mock/v1",
        "model": "m",
    }
    return api.post("/api/v1/providers", json=body).json()["id"]


def _wait_for(api: TestClient, run_id: str, status: str) -> dict[str, Any]:
    deadline = time.monotonic() + POLL_TIMEOUT_S
    while time.monotonic() < deadline:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] == status:
            return run
        time.sleep(0.02)
    raise AssertionError(f"Run never reached {status}; last={run['status']}")


def test_run_waits_for_approval_then_completes(api: TestClient, tmp_path: Path) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    run = api.post(
        "/api/v1/runs",
        json={"task": "make hello", "provider_id": _provider(api), "workspace": str(workspace)},
    ).json()

    _wait_for(api, run["id"], "awaiting_approval")
    assert not (workspace / "hello.txt").exists()
    [pending] = api.get("/api/v1/approvals", params={"status": "pending"}).json()
    assert pending["tool"] == "write_file"

    decided = api.post(f"/api/v1/approvals/{pending['id']}", json={"decision": "approve"})
    finished = _wait_for(api, run["id"], "completed")

    assert decided.json()["status"] == "approved"
    assert finished["result"] == "Created hello.txt."
    # The tool-call reply reports no usage; only the final reply counts.
    assert (finished["input_tokens"], finished["output_tokens"]) == (120, 30)
    assert (workspace / "hello.txt").read_text() == "hi"
    types = [e["type"] for e in api.get(f"/api/v1/runs/{run['id']}/events.json").json()]
    assert types[0] == "run.started" and types[-1] == "run.completed"
    assert "approval.requested" in types and "tool.result" in types


def test_sse_replays_events_of_finished_run(api: TestClient, tmp_path: Path) -> None:
    run = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": _provider(api), "workspace": str(tmp_path)},
    ).json()
    _wait_for(api, run["id"], "awaiting_approval")
    approval = api.get("/api/v1/approvals", params={"status": "pending"}).json()[0]
    api.post(f"/api/v1/approvals/{approval['id']}", json={"decision": "reject"})
    _wait_for(api, run["id"], "completed")

    with api.stream("GET", f"/api/v1/runs/{run['id']}/events") as response:
        body = "".join(response.iter_text())

    assert response.headers["content-type"].startswith("text/event-stream")
    assert '"type": "run.completed"' in body
    assert '"rejected": true' in body


def test_cancel_while_awaiting_approval(api: TestClient, tmp_path: Path) -> None:
    run = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": _provider(api), "workspace": str(tmp_path)},
    ).json()
    _wait_for(api, run["id"], "awaiting_approval")

    cancelled = api.post(f"/api/v1/runs/{run['id']}/cancel").json()

    assert cancelled["status"] == "cancelled"
    assert api.get("/api/v1/approvals", params={"status": "pending"}).json() == []
    types = [e["type"] for e in api.get(f"/api/v1/runs/{run['id']}/events.json").json()]
    assert types[-2:] == ["approval.expired", "run.cancelled"]
    again = api.post(f"/api/v1/runs/{run['id']}/cancel")
    assert again.status_code == 409


def test_rejects_missing_workspace_and_unknown_provider(api: TestClient, tmp_path: Path) -> None:
    provider_id = _provider(api)
    missing = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": provider_id, "workspace": str(tmp_path / "nope")},
    )
    unknown = api.post("/api/v1/runs", json={"task": "t", "provider_id": "nope"})

    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "invalid_workspace"
    assert unknown.status_code == 404


def test_team_mode_is_stored_and_invalid_modes_rejected(api: TestClient, tmp_path: Path) -> None:
    provider_id = _provider(api)

    run = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": provider_id, "workspace": str(tmp_path), "mode": "team"},
    ).json()
    bad = api.post("/api/v1/runs", json={"task": "t", "provider_id": provider_id, "mode": "swarm"})

    assert run["mode"] == "team"
    assert api.get(f"/api/v1/runs/{run['id']}").json()["mode"] == "team"
    assert bad.status_code == 422
    api.post(f"/api/v1/runs/{run['id']}/cancel")


def test_monitoring_summary_and_resources(api: TestClient, tmp_path: Path) -> None:
    provider_id = _provider(api)
    run = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": provider_id, "workspace": str(tmp_path)},
    ).json()
    _wait_for(api, run["id"], "awaiting_approval")
    approval = api.get("/api/v1/approvals", params={"status": "pending"}).json()[0]
    api.post(f"/api/v1/approvals/{approval['id']}", json={"decision": "approve"})
    _wait_for(api, run["id"], "completed")

    summary = api.get("/api/v1/monitoring/summary").json()
    resources = api.get("/api/v1/monitoring/resources").json()

    assert summary["total_runs"] == 1 and summary["runs_by_status"] == {"completed": 1}
    assert summary["tokens"] == {"input": 120, "output": 30}
    assert summary["by_provider"][0]["name"] == "Mock" and summary["by_provider"][0]["runs"] == 1
    assert len(summary["activity"]) == 14 and summary["activity"][-1]["runs"] == 1
    assert 0 <= resources["cpu_percent"] <= 100 and resources["memory"]["total"] > 0
    assert resources["disks"][0]["label"] == "Data" and resources["process"]["rss"] > 0
