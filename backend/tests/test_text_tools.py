"""Models that write tool calls as text (e.g. qwen2.5-coder:3b on Ollama) must still act."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agentforge.agent.loop import AgentLoop, Decision
from agentforge.agent.text_tools import looks_like_tool_call, parse_text_tool_calls
from agentforge.agent.workspace import Workspace
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec

# Verbatim shape of the failing run's executor reply.
FENCED_WRITE = (
    "```json\n"
    '{"name": "write_file", "arguments": {"path": "test/test.py", '
    '"content": "import unittest\\n"}}\n'
    "```"
)


def test_parses_fenced_and_bare_calls_for_allowed_tools_only() -> None:
    text = FENCED_WRITE + '\nthen {"name": "delete_disk", "arguments": {}}'

    calls = parse_text_tool_calls(text, {"write_file", "read_file"}, step=1)

    assert [c.name for c in calls] == ["write_file"]
    assert calls[0].arguments["path"] == "test/test.py"


def test_accepts_arguments_as_json_string() -> None:
    text = '{"name": "read_file", "arguments": "{\\"path\\": \\"a.py\\"}"}'

    [call] = parse_text_tool_calls(text, {"read_file"}, step=2)

    assert call.arguments == {"path": "a.py"}


def test_plain_prose_is_not_a_tool_call() -> None:
    assert parse_text_tool_calls("Created the file. {braces} in prose", {"write_file"}, 1) == ()
    assert not looks_like_tool_call("All done, tests pass.")


class Scripted:
    def __init__(self, replies: list[str]) -> None:
        self._replies = list(replies)
        self.seen: list[list[Message]] = []

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        self.seen.append(list(messages))
        return AssistantTurn(self._replies.pop(0))


async def _run(tmp_path: Path, replies: list[str]) -> tuple[str, list[str], Scripted]:
    events: list[str] = []
    model = Scripted(replies)

    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append(kind)

    async def approve(_: ToolCall) -> Decision:
        return Decision(True)

    ws = Workspace(tmp_path, max_output_chars=5000, command_timeout_s=10)
    loop = AgentLoop(model, ws, emit=emit, request_approval=approve, max_steps=5)
    return await loop.run("create a test file"), events, model


@pytest.mark.anyio
async def test_text_tool_call_is_executed_not_treated_as_final_answer(tmp_path: Path) -> None:
    summary, events, _ = await _run(tmp_path, [FENCED_WRITE, "Created test/test.py."])

    assert (tmp_path / "test" / "test.py").read_text() == "import unittest\n"
    assert summary == "Created test/test.py."
    assert events.count("tool.call") == 1
    assert events.count("assistant.message") == 1, "only the plain summary is shown"


@pytest.mark.anyio
async def test_unusable_text_call_gets_a_correction_instead_of_finishing(tmp_path: Path) -> None:
    bad = '{"name": "create_file", "arguments": {"path": "x.py"}}'

    summary, _, model = await _run(tmp_path, [bad, "Nothing to do."])

    nudge = model.seen[1][-1]
    assert nudge.role == "user" and "could not be executed" in nudge.content
    assert summary == "Nothing to do."
