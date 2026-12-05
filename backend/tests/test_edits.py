"""Tests for exact-match edits, previews and their use in the agent loop."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agentforge.agent.edits import apply_edit, unified_diff
from agentforge.agent.loop import AgentLoop, Decision
from agentforge.agent.workspace import Workspace, WorkspaceError
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec


def test_apply_edit_replaces_single_match() -> None:
    assert apply_edit("a = 1\nb = 2\n", "b = 2", "b = 3") == "a = 1\nb = 3\n"


@pytest.mark.parametrize(
    ("old", "message"),
    [("", "must not be empty"), ("zzz", "not found"), ("x", "matches 2 places")],
)
def test_apply_edit_rejects_ambiguous_or_missing(old: str, message: str) -> None:
    with pytest.raises(WorkspaceError, match=message):
        apply_edit("x\nx\n", old, "y")


def test_apply_edit_keeps_crlf_files_crlf() -> None:
    text = "one\r\ntwo\r\nthree\r\n"

    assert apply_edit(text, "one\ntwo", "one\n2") == "one\r\n2\r\nthree\r\n"


def test_unified_diff_marks_changes() -> None:
    diff = unified_diff("f.py", "a\nb\n", "a\nc\n")

    assert "--- a/f.py" in diff and "+++ b/f.py" in diff
    assert "-b" in diff and "+c" in diff


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path, max_output_chars=10_000, command_timeout_s=10)


@pytest.mark.anyio
async def test_edit_and_preview_on_disk(ws: Workspace, tmp_path: Path) -> None:
    (tmp_path / "app.py").write_bytes(b"x = 1\r\ny = 2\r\n")

    preview = await ws.preview_edit("app.py", "y = 2", "y = 3")
    message = await ws.edit_file("app.py", "y = 2", "y = 3")

    assert "+y = 3" in preview
    assert message == "Edited app.py."
    assert (tmp_path / "app.py").read_bytes() == b"x = 1\r\ny = 3\r\n"


@pytest.mark.anyio
async def test_preview_write_diffs_only_existing_files(ws: Workspace, tmp_path: Path) -> None:
    (tmp_path / "old.txt").write_text("before\n")

    assert await ws.preview_write("new.txt", "hi") is None
    assert "+after" in (await ws.preview_write("old.txt", "after\n") or "")


class OneCallProvider:
    def __init__(self, call: ToolCall) -> None:
        self._turns = [AssistantTurn("", (call,)), AssistantTurn("done")]
        self.seen: list[list[Message]] = []

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        self.seen.append(list(messages))
        return self._turns.pop(0)


async def _run(ws: Workspace, call: ToolCall) -> tuple[list[Any], list[ToolCall], OneCallProvider]:
    events: list[Any] = []
    asked: list[ToolCall] = []

    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append((kind, data))

    async def approve(c: ToolCall) -> Decision:
        asked.append(c)
        return Decision(True)

    provider = OneCallProvider(call)
    loop = AgentLoop(provider, ws, emit=emit, request_approval=approve, max_steps=3)
    await loop.run("task")
    return events, asked, provider


@pytest.mark.anyio
async def test_loop_sends_diff_preview_with_tool_call(ws: Workspace, tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("hello\n")
    call = ToolCall("e1", "edit_file", {"path": "a.txt", "old_text": "hello", "new_text": "bye"})

    events, asked, _ = await _run(ws, call)

    tool_call = next(data for kind, data in events if kind == "tool.call")
    assert "+bye" in tool_call["preview"]
    assert asked == [call]
    assert (tmp_path / "a.txt").read_text() == "bye\n"


@pytest.mark.anyio
async def test_loop_skips_approval_when_edit_cannot_apply(ws: Workspace, tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("hello\n")
    call = ToolCall("e1", "edit_file", {"path": "a.txt", "old_text": "missing", "new_text": "x"})

    _, asked, provider = await _run(ws, call)

    assert asked == []
    assert "not found" in provider.seen[1][-1].content
