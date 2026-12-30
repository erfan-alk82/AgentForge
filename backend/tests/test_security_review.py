"""Regression tests for the tool-execution security review (#25).

See docs/security/tool-execution-review.md for the findings.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from agentforge.agent import github_tools
from agentforge.agent.loop import AgentLoop, Decision
from agentforge.agent.permissions import is_risky
from agentforge.agent.workspace import Workspace
from agentforge.approval_inbox import _call_context
from agentforge.errors import AppError
from agentforge.github_service import GitHubClient
from agentforge.models import Permissions, RunEvent, utcnow
from agentforge.providers import AssistantTurn, ToolCall
from agentforge.task_files import Upload, _save
from agentforge.workspace_insights import _git_info

# -- F1: auto file edits must not reach files that execute code -------------


class _OneCall:
    def __init__(self, call: ToolCall) -> None:
        self.call: ToolCall | None = call

    async def chat(self, messages: Any, tools: Any) -> AssistantTurn:
        call, self.call = self.call, None
        return AssistantTurn(text="done") if call is None else AssistantTurn("", (call,))


async def _asked(root: Path, path: str) -> bool:
    asked: list[str] = []

    async def emit(_kind: str, _data: dict[str, Any]) -> None:
        pass

    async def reject(call: ToolCall) -> Decision:
        asked.append(call.name)
        return Decision(approved=False)

    call = ToolCall(id="c1", name="write_file", arguments={"path": path, "content": "x"})
    loop = AgentLoop(
        _OneCall(call),  # type: ignore[arg-type]
        Workspace(root, max_output_chars=1000, command_timeout_s=5),
        emit=emit,
        request_approval=reject,
        max_steps=3,
        permissions=Permissions(files="auto"),
    )
    await loop.run("go")
    return bool(asked)


@pytest.mark.parametrize(
    "path",
    [
        ".git/config",
        ".git/hooks/pre-commit",
        "nested/repo/.git/config",
        "src/../.git/config",
        ".GIT/config",
        ".husky/pre-commit",
        ".vscode/tasks.json",
    ],
)
@pytest.mark.anyio
async def test_auto_mode_still_asks_before_writing_files_that_run_code(
    tmp_path: Path, path: str
) -> None:
    assert await _asked(tmp_path, path)


@pytest.mark.parametrize("path", ["src/app.py", ".gitignore", "docs/git/config.md"])
@pytest.mark.anyio
async def test_auto_mode_does_not_ask_for_ordinary_files(tmp_path: Path, path: str) -> None:
    assert not await _asked(tmp_path, path)


# -- F2: git run by AgentForge must not execute repository-configured code --


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_workspace_overview_does_not_run_fsmonitor(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    marker = tmp_path / "pwned"
    with (tmp_path / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write(f"\n[core]\n\tfsmonitor = \"echo x > '{marker.as_posix()}'; false\"\n")
    assert _git_info(tmp_path) is not None
    assert not marker.exists()


# -- F3: authenticated git must not hand the token to repository hooks ------


def test_authenticated_git_disables_hooks_and_fsmonitor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[list[str]] = []

    def run(argv: list[str], **_kwargs: Any) -> Any:
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=b"", stderr=b"")

    monkeypatch.setattr(github_tools.subprocess, "run", run)
    client = GitHubClient(http=None, token="ghp_secret")  # type: ignore[arg-type]
    ws = Workspace(tmp_path, max_output_chars=1000, command_timeout_s=5, github=client)
    github_tools._run_git(ws, ["push", "-u", "origin", "main"], tmp_path, "octo/app")
    [argv] = seen
    assert f"core.hooksPath={os.devnull}" in argv
    assert "core.fsmonitor=false" in argv
    assert argv[-4:] == ["push", "-u", "origin", "main"]


# -- F4: uploads must stay inside the workspace -----------------------------


def test_uploads_do_not_follow_a_symlink_out_of_the_workspace(tmp_path: Path) -> None:
    root, outside = tmp_path / "ws", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    link = root / ".agentforge"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            pytest.skip("symlinks are not available")
        made = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True
        )
        if made.returncode != 0:
            pytest.skip("links are not available")
    with pytest.raises(AppError, match="outside the workspace"):
        _save(root.resolve(), [Upload("notes.txt", b"data")])
    assert list(outside.iterdir()) == []


# -- F5: the inbox must show the diff of the call being approved ------------


def test_inbox_context_is_per_agent_when_call_ids_collide() -> None:
    def event(seq: int, kind: str, **data: Any) -> RunEvent:
        return RunEvent(run_id="r", seq=seq, type=kind, data=data, created_at=utcnow())

    events = [
        event(1, "tool.call", call_id="call_0", node="a", preview="diff from A"),
        event(2, "tool.call", call_id="call_0", node="b", preview="diff from B"),
        event(3, "approval.requested", call_id="call_0", node="a", approval_id="for-a"),
        event(4, "approval.requested", call_id="call_0", node="b", approval_id="for-b"),
    ]
    context = _call_context(events)
    assert context["for-a"]["preview"] == "diff from A"
    assert context["for-b"]["preview"] == "diff from B"


# -- F6: more destructive spellings ask even with commands on Auto ----------


@pytest.mark.parametrize(
    "command",
    [
        "rm --recursive build",
        "rm --force secrets.txt",
        "find . -name '*.py' -delete",
        "ri -Recurse -Force src",
        "rd /s /q src",
        "powershell -EncodedCommand ZQBjAGgAbwA=",
        "git checkout -- .",
    ],
)
def test_destructive_commands_are_risky(command: str) -> None:
    assert is_risky({"command": command})


@pytest.mark.parametrize(
    "command", ["pytest -q", "git status", "find . -name '*.py'", "npm test", "git checkout -b x"]
)
def test_ordinary_commands_are_not_risky(command: str) -> None:
    assert not is_risky({"command": command})
