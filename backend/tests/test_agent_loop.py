"""Agent loop tests with a scripted provider (no network)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agentforge.agent.loop import AgentLoop, Decision, StepLimitError
from agentforge.agent.workspace import Workspace
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec


class ScriptedProvider:
    def __init__(self, turns: list[AssistantTurn]) -> None:
        self._turns = list(turns)
        self.seen: list[list[Message]] = []

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        self.seen.append(list(messages))
        return self._turns.pop(0) if self._turns else AssistantTurn(text="", tool_calls=())


def _write_call() -> ToolCall:
    return ToolCall("c1", "write_file", {"path": "out.txt", "content": "hi"})


def _loop(
    provider: ScriptedProvider, tmp_path: Path, decision: Decision, events: list[Any]
) -> AgentLoop:
    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append((kind, data))

    async def approve(_: ToolCall) -> Decision:
        return decision

    workspace = Workspace(tmp_path, max_output_chars=1000, command_timeout_s=10)
    return AgentLoop(provider, workspace, emit=emit, request_approval=approve, max_steps=3)


@pytest.mark.anyio
async def test_approved_write_changes_the_file(tmp_path: Path) -> None:
    provider = ScriptedProvider(
        [AssistantTurn("", (_write_call(),)), AssistantTurn("Wrote the file.")]
    )
    events: list[Any] = []

    summary = await _loop(provider, tmp_path, Decision(True), events).run("write hi")

    assert summary == "Wrote the file."
    assert (tmp_path / "out.txt").read_text() == "hi"
    results = [data for kind, data in events if kind == "tool.result"]
    assert results[0]["ok"] is True


@pytest.mark.anyio
async def test_rejected_write_is_reported_to_the_model(tmp_path: Path) -> None:
    provider = ScriptedProvider([AssistantTurn("", (_write_call(),)), AssistantTurn("Ok.")])
    events: list[Any] = []

    await _loop(provider, tmp_path, Decision(False, "not now"), events).run("write hi")

    assert not (tmp_path / "out.txt").exists()
    tool_message = provider.seen[1][-1]
    assert tool_message.role == "tool"
    assert "rejected" in tool_message.content and "not now" in tool_message.content


@pytest.mark.anyio
async def test_read_only_tools_do_not_need_approval(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("content")
    call = ToolCall("r1", "read_file", {"path": "a.txt"})
    provider = ScriptedProvider([AssistantTurn("", (call,)), AssistantTurn("Read it.")])
    events: list[Any] = []

    await _loop(provider, tmp_path, Decision(False), events).run("read")

    assert provider.seen[1][-1].content == "content"


@pytest.mark.anyio
async def test_traversal_attempt_returns_tool_error(tmp_path: Path) -> None:
    call = ToolCall("r1", "read_file", {"path": "../../secret"})
    provider = ScriptedProvider([AssistantTurn("", (call,)), AssistantTurn("Done.")])
    events: list[Any] = []

    await _loop(provider, tmp_path, Decision(True), events).run("read")

    assert "outside the workspace" in provider.seen[1][-1].content


@pytest.mark.anyio
async def test_unknown_tool_and_step_limit(tmp_path: Path) -> None:
    call = ToolCall("x", "delete_everything", {})
    provider = ScriptedProvider([AssistantTurn("", (call,))] * 3)
    events: list[Any] = []

    with pytest.raises(StepLimitError):
        await _loop(provider, tmp_path, Decision(True), events).run("loop")

    assert "is not available" in provider.seen[1][-1].content
