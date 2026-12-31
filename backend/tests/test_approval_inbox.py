"""Approval inbox: pending approvals across tasks, with context, and batch decisions."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.approval_inbox import _call_context, decide_many
from agentforge.config import Settings
from agentforge.errors import ConflictError
from agentforge.models import ApprovalRecord, ApprovalStatus, RunEvent

POLL_TIMEOUT_S = 10.0


def _model() -> Callable[[httpx.Request], httpx.Response]:
    """Writes a file named after the task, then finishes."""

    def handler(request: httpx.Request) -> httpx.Response:
        messages = json.loads(request.content)["messages"]
        if any(m["role"] == "tool" for m in messages):
            return httpx.Response(200, json={"choices": [{"message": {"content": "Done."}}]})
        task = next(m["content"] for m in messages if m["role"] == "user")
        name = task.split()[0]
        call = {
            "id": "c1",
            "type": "function",
            "function": {
                "name": "write_file",
                "arguments": json.dumps({"path": f"{name}.txt", "content": "hi\n"}),
            },
        }
        reply = {"choices": [{"message": {"content": "", "tool_calls": [call]}}]}
        return httpx.Response(200, json=reply)

    return handler


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(_model()))
    with TestClient(create_app(settings, http)) as client:
        yield client


def _start(api: TestClient, task: str, workspace: Path) -> str:
    provider = {
        "name": "Mock",
        "kind": "openai_compatible",
        "base_url": "http://m/v1",
        "model": "m",
    }
    provider_id = api.post("/api/v1/providers", json=provider).json()["id"]
    body = {"task": task, "provider_id": provider_id, "workspace": str(workspace)}
    return api.post("/api/v1/runs", json=body).json()["id"]


def _wait(api: TestClient, run_id: str, status: str) -> None:
    deadline = time.monotonic() + POLL_TIMEOUT_S
    while time.monotonic() < deadline:
        if api.get(f"/api/v1/runs/{run_id}").json()["status"] == status:
            return
        time.sleep(0.02)
    raise AssertionError(f"Run {run_id} never reached {status}")


def test_inbox_lists_pending_approvals_across_tasks_with_context(
    api: TestClient, tmp_path: Path
) -> None:
    (tmp_path / "alpha.txt").write_text("old\n")  # an existing file gets a diff preview
    first = _start(api, "alpha task", tmp_path)
    _wait(api, first, "awaiting_approval")
    second = _start(api, "beta task", tmp_path)
    _wait(api, second, "awaiting_approval")

    inbox = api.get("/api/v1/approvals/inbox").json()

    assert [i["run_id"] for i in inbox] == [first, second], "oldest first"
    item = inbox[0]
    assert item["run_task"] == "alpha task" and item["workspace"] == str(tmp_path)
    assert item["tool"] == "write_file" and item["arguments"]["path"] == "alpha.txt"
    assert item["run_status"] == "awaiting_approval"
    assert item["approval_reason"] == "File changes require approval for this task."
    assert item["preview"] and "alpha.txt" in item["preview"], "the diff to review"
    assert inbox[1]["preview"] is None, "a new file has no diff; the UI shows its content"


def test_batch_decides_each_and_reports_per_item(api: TestClient, tmp_path: Path) -> None:
    runs = [_start(api, f"{name} task", tmp_path) for name in ("one", "two")]
    for run_id in runs:
        _wait(api, run_id, "awaiting_approval")
    ids = [i["id"] for i in api.get("/api/v1/approvals/inbox").json()]

    results = api.post(
        "/api/v1/approvals/batch",
        json={"approval_ids": [ids[0], "missing", ids[0]], "decision": "approve"},
    ).json()

    assert [(r["approval_id"], r["ok"]) for r in results] == [(ids[0], True), ("missing", False)]
    assert results[0]["status"] == "approved" and results[1]["error"]
    _wait(api, runs[0], "completed")
    assert (tmp_path / "one.txt").exists()

    rejected = api.post(
        "/api/v1/approvals/batch",
        json={"approval_ids": [ids[1]], "decision": "reject", "reason": "not now"},
    ).json()
    assert rejected[0]["status"] == "rejected"
    _wait(api, runs[1], "completed")
    assert not (tmp_path / "two.txt").exists()
    assert api.get("/api/v1/approvals/inbox").json() == []


def test_batch_needs_ids_and_caps_its_size(api: TestClient) -> None:
    empty = api.post("/api/v1/approvals/batch", json={"approval_ids": [], "decision": "reject"})
    too_many = api.post(
        "/api/v1/approvals/batch",
        json={"approval_ids": [str(i) for i in range(51)], "decision": "reject"},
    )
    assert empty.status_code == 422 and too_many.status_code == 422


def test_context_uses_the_latest_call_before_the_request() -> None:
    def event(seq: int, kind: str, **data: Any) -> RunEvent:
        return RunEvent(run_id="r", seq=seq, type=kind, data=data, created_at=datetime.now(UTC))

    events = [
        event(1, "tool.call", call_id="c1", agent="Planner", preview="old"),
        event(2, "approval.requested", call_id="c1", approval_id="a1"),
        event(3, "tool.call", call_id="c1", agent="Executor", node="n2", preview="new"),
        event(4, "approval.requested", call_id="c1", approval_id="a2"),
        event(5, "approval.requested", call_id="c9", approval_id="a3"),
    ]
    context = _call_context(events)
    assert context["a1"]["agent"] == "Planner"
    assert (context["a2"]["agent"], context["a2"]["node"]) == ("Executor", "n2")
    assert context["a3"] == {}


@pytest.mark.anyio
async def test_decide_many_keeps_going_after_a_conflict() -> None:
    class Decider:
        async def decide(self, approval_id: str, approve: bool, reason: str | None) -> Any:
            if approval_id == "done":
                raise ConflictError("approval_not_pending", "Approval is no longer pending.")
            return ApprovalRecord(
                id=approval_id,
                run_id="r",
                tool="t",
                arguments={},
                status=ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED,
                created_at=datetime.now(UTC),
            )

    results = await decide_many(Decider(), ["done", "a"], approve=False, reason=None)
    assert [(r.ok, r.status) for r in results] == [(False, None), (True, ApprovalStatus.REJECTED)]
