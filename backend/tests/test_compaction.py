"""Default context limit and summarising compaction (#88)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.providers import AssistantTurn, Message, ProviderError, ToolCall, ToolSpec, Usage
from agentforge.providers.compaction import (
    OMITTED,
    RECORD_HEADER,
    CompactingProvider,
    default_limit,
)

SPEC = "docs/specs/abc-feature.md"


class Model:
    """Answers summary requests (no tools) and agent requests, and records both."""

    def __init__(self, summary: str | ProviderError = "I read the files.") -> None:
        self.summary = summary
        self.summaries: list[list[Message]] = []
        self.requests: list[list[Message]] = []

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        if messages[0].content.startswith("You condense"):
            self.summaries.append(messages)
            if isinstance(self.summary, ProviderError):
                raise self.summary
            return AssistantTurn(text=self.summary, usage=Usage(100, 10))
        self.requests.append(messages)
        return AssistantTurn(text="ok", usage=Usage(5, 1))


def _read(n: int, path: str, output: str) -> list[Message]:
    call = ToolCall(id=f"c{n}", name="read_file", arguments={"path": path})
    return [
        Message(role="assistant", tool_calls=(call,)),
        Message(role="tool", content=output, tool_call_id=call.id),
    ]


def _history(rounds: int, chars: int = 4000, task: str = "the task") -> list[Message]:
    messages = [Message(role="system", content="rules"), Message(role="user", content=task)]
    for n in range(rounds):
        messages += _read(n, f"{n}.txt", str(n) * chars)
    return messages


def _calls_match_results(messages: list[Message]) -> bool:
    calls = {c.id for m in messages for c in m.tool_calls}
    return calls == {m.tool_call_id for m in messages if m.role == "tool"}


@pytest.mark.parametrize(
    ("window", "reply", "model_max", "expected"),
    [
        (None, None, None, None),
        (128_000, None, 16_384, 98_816),
        (128_000, 4000, 16_384, 111_200),
        (1_000_000, None, 128_000, 772_000),
        (8000, None, None, 5200),
        (8000, 7000, None, None),
    ],
)
def test_default_limit_leaves_room_for_the_reply(
    window: int | None, reply: int | None, model_max: int | None, expected: int | None
) -> None:
    assert default_limit(window, reply, model_max) == expected


@pytest.mark.anyio
async def test_a_request_within_the_limit_is_sent_unchanged() -> None:
    model = Model()
    messages = _history(2, 100)
    await CompactingProvider(model, 5000, strict=False).chat(messages, [])
    assert model.requests == [messages] and model.summaries == []


@pytest.mark.anyio
async def test_old_history_is_summarised_and_labelled() -> None:
    model = Model()
    seen: list[tuple[int, bool]] = []

    async def on_compact(messages: int, summarised: bool) -> None:
        seen.append((messages, summarised))

    messages = _history(6)
    provider = CompactingProvider(model, 4000, strict=True, on_compact=on_compact)
    turn = await provider.chat(messages, [])

    [request] = model.requests
    assert request[0].content == "rules"
    assert request[1].content.startswith(f"the task\n\n{RECORD_HEADER}\nI read the files.")
    assert request[-1].content == "5" * 4000
    assert len(request) < len(messages) and _calls_match_results(request)
    assert seen == [(len(messages) - len(request), True)]
    # The summary's tokens are reported along with the reply's.
    assert turn.usage == Usage(105, 11)
    assert messages[1].content == "the task"  # the agent's own history is untouched


@pytest.mark.anyio
async def test_the_summary_is_reused_and_then_extended() -> None:
    model = Model()
    provider = CompactingProvider(model, 4000, strict=True)
    messages = _history(6)
    await provider.chat(messages, [])
    messages += _read(6, "6.txt", "short")
    await provider.chat(messages, [])
    assert len(model.summaries) == 1
    assert RECORD_HEADER in model.requests[-1][1].content

    for n in range(7, 11):
        messages += _read(n, f"{n}.txt", "y" * 4000)
    await provider.chat(messages, [])
    assert len(model.summaries) == 2
    assert model.summaries[-1][1].content.startswith("Record so far:\nI read the files.")


@pytest.mark.anyio
async def test_the_summary_request_is_bounded() -> None:
    model = Model()
    await CompactingProvider(model, 3000, strict=False).chat(_history(60), [])
    [request] = model.summaries
    assert sum(len(m.content) for m in request) < 3000 * 4


@pytest.mark.anyio
async def test_a_failed_summary_drops_the_history_instead() -> None:
    model = Model(ProviderError("budget_exceeded", "used up"))
    await CompactingProvider(model, 4000, strict=True).chat(_history(6), [])
    [request] = model.requests
    assert OMITTED in request[1].content and _calls_match_results(request)


@pytest.mark.anyio
async def test_reads_of_the_specification_are_kept() -> None:
    model = Model()
    task = f"Implement {SPEC}. Read it first."
    messages = _history(0, task=task)
    messages += _read(100, SPEC, "ACCEPTANCE CRITERIA")
    messages += _history(6, task=task)[2:]
    await CompactingProvider(model, 4000, strict=True).chat(messages, [])
    [request] = model.requests
    assert any(m.content == "ACCEPTANCE CRITERIA" for m in request)
    assert _calls_match_results(request)
    assert "ACCEPTANCE CRITERIA" not in model.summaries[0][1].content


@pytest.mark.anyio
async def test_a_default_limit_shortens_the_latest_output_rather_than_failing() -> None:
    model = Model()
    await CompactingProvider(model, 2000, strict=False).chat(_history(1, 40_000), [])
    [request] = model.requests
    assert "shortened" in request[-1].content and len(request[-1].content) < 8000
    assert _calls_match_results(request)


@pytest.mark.anyio
async def test_the_agents_own_limit_still_refuses_what_cannot_fit() -> None:
    model = Model()
    with pytest.raises(ProviderError, match="context limit"):
        await CompactingProvider(model, 2000, strict=True).chat(_history(1, 40_000), [])
    assert model.requests == []


# -- a whole run -------------------------------------------------------------


def _call_reply(n: int, path: str) -> dict[str, Any]:
    function = {"name": "read_file", "arguments": json.dumps({"path": path})}
    call = {"id": f"call{n}", "type": "function", "function": function}
    return {"choices": [{"message": {"content": None, "tool_calls": [call]}}]}


def test_a_long_run_finishes_and_keeps_the_task_and_spec(
    settings: Settings, tmp_path: Path
) -> None:
    (tmp_path / "docs" / "specs").mkdir(parents=True)
    (tmp_path / SPEC).write_text("ACCEPTANCE CRITERIA", encoding="utf-8")
    paths = [SPEC]
    for n in range(6):
        (tmp_path / f"{n}.txt").write_text(str(n) * 12_000, encoding="utf-8")
        paths.append(f"{n}.txt")
    seen: list[dict[str, Any]] = []
    steps = iter(paths)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        payload = json.loads(request.content)
        if "tools" not in payload:
            return httpx.Response(200, json={"choices": [{"message": {"content": "Read some."}}]})
        seen.append(payload)
        path = next(steps, None)
        if path is None:
            return httpx.Response(200, json={"choices": [{"message": {"content": "Done."}}]})
        return httpx.Response(200, json=_call_reply(len(seen), path))

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with TestClient(create_app(settings, http)) as client:
        provider = client.post(
            "/api/v1/providers",
            json={
                "name": "Small",
                "kind": "openai_compatible",
                "base_url": "https://small.test/v1",
                "model": "m",
                "capabilities": {"context_window": 16_000},
            },
        ).json()
        task = f"Implement {SPEC}. Read it first."
        run = client.post(
            "/api/v1/runs",
            json={"task": task, "provider_id": provider["id"], "workspace": str(tmp_path)},
        ).json()
        deadline = time.monotonic() + 10
        while run["status"] not in ("completed", "failed", "cancelled"):
            assert time.monotonic() < deadline, "run did not finish"
            time.sleep(0.02)
            run = client.get(f"/api/v1/runs/{run['id']}").json()
        events = client.get(f"/api/v1/runs/{run['id']}/events.json").json()

    assert run["status"] == "completed", run["error"]
    assert any(e["type"] == "context.compacted" for e in events)
    last = seen[-1]["messages"]
    assert last[1]["content"].startswith(task) and "Read some." in last[1]["content"]
    assert any(m["role"] == "tool" and "ACCEPTANCE CRITERIA" in m["content"] for m in last)
    assert len(last) < 2 + 2 * len(paths)
