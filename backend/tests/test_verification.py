"""Changes must pass the project's checks before they are done or published (ADR 0026)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.agent.checks import Checks, VerificationError
from agentforge.agent.loop import AgentLoop, Decision
from agentforge.agent.roles import PublishGuard
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent.workspace import Workspace
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec


class Scripted:
    def __init__(self, turns: list[AssistantTurn]) -> None:
        self._turns = list(turns)
        self.seen: list[list[Message]] = []

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        self.seen.append(list(messages))
        return self._turns.pop(0) if self._turns else AssistantTurn("Done.")


def _write(call_id: str, text: str) -> AssistantTurn:
    return AssistantTurn("", (ToolCall(call_id, "write_file", {"path": "a.txt", "content": text}),))


def _loop(
    provider: Scripted, tmp_path: Path, events: list[Any], guard: PublishGuard | None = None
) -> AgentLoop:
    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append((kind, data))

    async def approve(_: ToolCall) -> Decision:
        return Decision(True)

    async def check(workspace: Workspace, _args: dict[str, Any]) -> str:
        good = (workspace.root / "a.txt").read_text() == "good"
        return f"Exit code: {0 if good else 1}\noutput"

    workspace = Workspace(tmp_path, max_output_chars=1000, command_timeout_s=10)
    checks = Checks((("test", "the tests"),), replace(TOOLS_BY_NAME["run_command"], handler=check))
    return AgentLoop(
        provider,
        workspace,
        emit=emit,
        request_approval=approve,
        max_steps=8,
        tools=(TOOLS_BY_NAME["write_file"], TOOLS_BY_NAME["run_command"]),
        checks=checks,
        guard=guard,
    )


def _passed(events: list[Any]) -> list[bool]:
    return [data["passed"] for kind, data in events if kind == "verification.completed"]


@pytest.mark.anyio
async def test_a_breaking_change_goes_back_until_the_checks_pass(tmp_path: Path) -> None:
    provider = Scripted([_write("1", "bad"), AssistantTurn("Done."), _write("2", "good")])
    events: list[Any] = []

    assert await _loop(provider, tmp_path, events).run("change it") == "Done."

    assert _passed(events) == [False, True]
    assert "checks pass" in provider.seen[2][-1].content


@pytest.mark.anyio
async def test_work_that_keeps_failing_is_never_done(tmp_path: Path) -> None:
    provider = Scripted([_write("1", "bad")])

    with pytest.raises(VerificationError, match="the tests"):
        await _loop(provider, tmp_path, []).run("change it")


@pytest.mark.anyio
async def test_nothing_is_pushed_while_the_checks_fail(tmp_path: Path) -> None:
    push = AssistantTurn("", (ToolCall("p", "run_command", {"command": "git push origin x"}),))
    provider = Scripted([_write("1", "bad"), push, _write("2", "good")])
    events: list[Any] = []

    await _loop(provider, tmp_path, events).run("change and push")

    refused = [d for k, d in events if k == "tool.result" and d["call_id"] == "p"]
    assert refused[0]["ok"] is False
    assert refused[0]["output"].startswith("Not published.")


@pytest.mark.anyio
async def test_a_guarded_push_says_the_whole_reason(tmp_path: Path) -> None:
    async def guard() -> str:
        return "tests/test_delete.py was weakened."

    push = AssistantTurn("", (ToolCall("p", "run_command", {"command": "git push origin x"}),))
    events: list[Any] = []

    await _loop(Scripted([push]), tmp_path, events, guard=guard).run("push")

    [refused] = [d for k, d in events if k == "tool.result" and d["call_id"] == "p"]
    assert refused["output"] == "Not published. tests/test_delete.py was weakened."


def test_a_project_owner_sets_the_commands(client: TestClient) -> None:
    project = next(p for p in client.get("/api/v1/projects").json() if p["current"])
    assert project["test_command"] == ""

    saved = client.patch(f"/api/v1/projects/{project['id']}", json={"test_command": " pytest "})

    assert saved.json()["test_command"] == "pytest"
    assert saved.json()["lint_command"] == ""
