"""Auto mode treats a shell command like the file tools treat the same change (ADR 0030)."""

from __future__ import annotations

import os
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from agentforge.agent.checks import Checks
from agentforge.agent.loop import AgentLoop, Decision
from agentforge.agent.permissions import is_risky, needs_approval
from agentforge.agent.shell_guard import POWERSHELL, SH, review
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent.workspace import Workspace
from agentforge.models import Permissions
from agentforge.providers import AssistantTurn, ToolCall

RUN = TOOLS_BY_NAME["run_command"]
AUTO = Permissions(files="auto", commands="auto", github="auto")
BOTH = (SH, POWERSHELL)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    for folder in ("src", "tests", ".git", ".vscode", "node_modules/.bin"):
        (workspace / folder).mkdir(parents=True)
    for name in ("src/app.py", "tests/test_app.py", "README.md", "node_modules/.bin/vitest"):
        (workspace / name).write_text("x", encoding="utf-8")
    return workspace


def _each(shells: tuple[str, ...], commands: list[str]) -> list[tuple[str, str]]:
    return [(shell, command) for shell in shells for command in commands]


# -- what still runs unasked -------------------------------------------------

EVERYDAY = [
    "ls",
    "ls -la src",
    "cat README.md src/app.py",
    "cat src/*.py",
    "echo done",
    "git status",
    "git --no-pager log --oneline -5",
    "git diff HEAD~1..HEAD",
    "git add src/app.py",
    'git commit -m "Fix /api/v1 and ../ handling"',
    "git checkout -b fix/x",
    "git push origin fix/x",
    "pytest",
    "pytest -q tests/test_app.py::test_it -k 'a or b'",
    "python -m pytest tests -x",
    "python src/app.py",
    "python --version",
    "npm test",
    "npm run build",
    "npm run test:unit",
    "npx vitest run",
    "uv run pytest",
    "ruff check .",
    "ruff format --check .",
    "mypy src",
    "tsc -b",
    "cargo test",
    "go test ./...",
    "make test",
    "cd src; ls",
    "pytest 2>&1",
    "mkdir build",
    "cp README.md src/copy.md",
]


@pytest.mark.parametrize(
    ("shell", "command"),
    _each(BOTH, EVERYDAY)
    + _each(
        (SH,),
        [
            "cat src/app.py | head",
            "grep -rn TODO src",
            "rg -n 'def main' src",
            "find . -name '*.py'",
            "sed -n 1,20p src/app.py",
            "wc -l src/app.py && git status",
            "pytest > /dev/null",
            "CI=1 npm test",
            ".venv/bin/pytest -q",
            "cd src && ls",
            "printf '%s\\n' a b | sort | uniq",
        ],
    )
    + _each(
        (POWERSHELL,),
        [
            "Get-ChildItem -Recurse src",
            "Get-Content -Path src\\app.py | Select-String -Pattern main",
            "Get-Content src\\app.py -TotalCount 20",
            "pytest > $null",
            ".venv\\Scripts\\python.exe -m pytest",
            "findstr /n /s main src\\*.py",
            "Set-Content -Path notes.txt -Value hello",
            "New-Item -ItemType Directory -Path build",
        ],
    ),
)
def test_ordinary_work_in_the_workspace_does_not_ask(root: Path, shell: str, command: str) -> None:
    assert review(command, root, shell).reason is None


# -- outside the workspace ---------------------------------------------------


@pytest.mark.parametrize(
    ("shell", "command"),
    _each(
        BOTH,
        [
            "cat ../secret.txt",
            "cat src/../../secret.txt",
            "cat ~/secret.txt",
            "cat /etc/passwd",
            "ls ..",
            "cp README.md ../copy.md",
            "cp ../secret.txt src/s.txt",
            "mkdir ../other",
            "echo hi > ../out.txt",
            "echo hi >> /tmp/out.txt",
            "pytest --rootdir=../other",
            "python ../script.py",
            "git diff --no-index ../a ../b",
            "cd ..; ls",
            "cd /; ls",
        ],
    )
    + _each((SH,), ["cat .*/secret.txt", "grep -f/etc/passwd x src", "cd src && cat ../../x"])
    + _each(
        (POWERSHELL,),
        [
            "Get-Content C:\\Windows\\win.ini",
            "Get-Content C:secret.txt",
            "Get-Content -Path:..\\secret.txt",
            "Get-Content README.md,..\\secret.txt",
            "Get-ChildItem env:",
            "Set-Content -Path ..\\out.txt -Value x",
        ],
    ),
)
def test_leaving_the_workspace_asks(root: Path, shell: str, command: str) -> None:
    assert review(command, root, shell).reason is not None


@pytest.mark.parametrize("shell", BOTH)
def test_a_link_out_of_the_workspace_asks(root: Path, shell: str) -> None:
    outside = root.parent / "outside"
    outside.mkdir()
    link = root / "link"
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
    assert review("cat link/x", root, shell).reason is not None
    assert review("cat lin*", root, shell).reason is not None


# -- protected folders -------------------------------------------------------


@pytest.mark.parametrize(
    ("shell", "command"),
    _each(
        BOTH,
        [
            "echo x > .git/config",
            "echo x > .GIT/config",
            "echo x >> src/../.git/config",
            "echo x > .husky/pre-commit",
            "cp README.md .vscode/tasks.json",
            "cp README.md .vscode",
            "mv src/app.py .git/hooks",
            "mkdir .husky",
            "cd .git; echo x > config",
            "python .git/hooks/x.py",
        ],
    )
    + _each(
        (SH,),
        [
            "echo x | tee .git/config",
            "touch .vscode/tasks.json",
            "echo x > '.git'/config",
            "echo x > .g\\it/config",
        ],
    )
    + _each(
        (POWERSHELL,),
        [
            "Set-Content .git\\config x",
            "Add-Content -Path .vscode\\tasks.json -Value x",
            "'x' | Out-File -FilePath .husky\\pre-commit",
            "New-Item -ItemType File -Path .git\\hooks\\pre-push",
            "Copy-Item README.md -Destination .git\\config",
            "Set-Content -LiteralPath .git\\config hello",
            "Out-File -LiteralPath .vscode\\tasks.json",
            "echo x > .git.\\config",
        ],
    ),
)
def test_writing_to_protected_folders_asks(root: Path, shell: str, command: str) -> None:
    assert needs_review(root, shell, command)


def needs_review(root: Path, shell: str, command: str) -> bool:
    return review(command, root, shell).reason is not None


# -- commands that are not understood ----------------------------------------


@pytest.mark.parametrize(
    ("shell", "command"),
    _each(
        BOTH,
        [
            "rm README.md",
            "some-tool --do-it",
            "python -c 'print(1)'",
            "python -m pip install x",
            "node -e 1",
            "npm install",
            "npm run deploy",
            "npx cowsay",
            "git config core.hooksPath x",
            "git -c core.pager=x log",
            "git checkout README.md",
            "git commit --amend",
            "git commit --no-verify -m x",
            "git push ../elsewhere main",
            "git push origin main:other",
            "git push -f",
            "git push origin +main",
            "git diff --output=out.patch",
            "echo $(whoami)",
            'echo "$HOME"',
            "echo `whoami`",
            "(ls)",
            "ls &",
            "ls; some-tool",
            "ls && some-tool",
            "ls | some-tool",
            "ls\nsome-tool",
            "echo 'unclosed",
            "ruff format .",
            "ruff check --fix",
            "black src",
            "npm run lint -- --fix",
            "pytest --basetemp=src",
            "pytest --basetem=src",
            "sh script.sh",
            "curl http://example.com",
        ],
    )
    + _each(
        (SH,),
        [
            "find . -exec cat {} \\;",
            "find . -delete",
            "sort -o README.md src/app.py",
            "uniq src/app.py README.md",
            "sed -i s/a/b/ src/app.py",
            "sed -n '1e id' src/app.py",
            "grep -R x .",
            "rg --pre cat x",
            "cat <<EOF\nx\nEOF",
            "PATH=. ls",
            "awk 1 src/app.py",
            "xargs ls",
            "env",
            "./src/app.py",
            "cp -r src copy",
            "cp src copy",
            "cp src/*.py tests",
            "cd nowhere; ls",
            "cd src || ls",
            "ls | cd src",
        ],
    )
    + _each(
        (POWERSHELL,),
        [
            "& ./x.ps1",
            ". .\\x.ps1",
            "iex 'ls'",
            "Invoke-Expression ls",
            "'x'",
            "[IO.File]::Delete('x')",
            "Get-ChildItem | ForEach-Object { $_ }",
            "Set-Content @params",
            "git log --% x",
            "Copy-Item src -Destination copy -Recurse",
            "New-Item -ItemType SymbolicLink -Path l -Value x",
            "Set-Content -Pa x y",
            "echo \u2018x\u2019",
            "Start-Process notepad",
            "Set-Content -Path '.gi*\\config' -Value x",
            "cd '.gi*'; echo x > config",
            "Copy-Item -Path 'src\\*' -Destination tests",
        ],
    ),
)
def test_commands_that_are_not_understood_ask(root: Path, shell: str, command: str) -> None:
    assert needs_review(root, shell, command)


@pytest.mark.parametrize(
    "command",
    [
        "git push --delete origin x",
        "git push --mirror",
        "git stash clear",
        "git restore .",
        "git branch -D old",
        "shred -u notes",
        "truncate -s 0 notes",
        "Format-Volume -DriveLetter D",
        "Restart-Computer",
    ],
)
def test_more_commands_always_ask(command: str) -> None:
    assert is_risky({"command": command})


def test_listing_branches_is_not_risky() -> None:
    assert not is_risky({"command": "git branch -d merged"})


# -- the same setting for the same change ------------------------------------


@pytest.mark.parametrize("command", ["echo x > notes.txt", "mkdir build", "git status > s.txt"])
def test_a_shell_change_follows_the_file_setting(root: Path, command: str) -> None:
    assert not needs_approval(RUN, {"command": command}, AUTO, root)
    for files in ("ask", "off"):
        permissions = Permissions(files=files, commands="auto")
        assert needs_approval(RUN, {"command": command}, permissions, root)


def test_a_shell_push_follows_the_github_setting(root: Path) -> None:
    push = {"command": "git push origin x"}
    assert not needs_approval(RUN, push, AUTO, root)
    assert needs_approval(RUN, push, Permissions(commands="auto"), root)


def test_a_command_without_a_workspace_asks() -> None:
    assert needs_approval(RUN, {"command": "ls"}, AUTO)


def test_the_projects_own_checks_keep_running_unless_risky() -> None:
    auto = Permissions(commands="auto")
    assert not needs_approval(RUN, {"command": "./ci.sh --all"}, auto, configured=True)
    assert needs_approval(RUN, {"command": "rm -rf x"}, auto, configured=True)
    assert needs_approval(RUN, {"command": "./ci.sh"}, Permissions(), configured=True)


def test_on_a_device_both_shells_have_to_agree(root: Path) -> None:
    remote = replace(RUN, remote=True)
    assert not needs_approval(remote, {"command": "git status"}, AUTO, root)
    for command in ("grep x src", f"cat {root / 'README.md'}", "cp README.md b"):
        assert needs_approval(remote, {"command": command}, AUTO, root)


def test_a_long_command_asks(root: Path) -> None:
    assert needs_review(root, SH, "echo " + "a" * 10_000)


# -- in the agent loop -------------------------------------------------------


class _Calls:
    def __init__(self, *calls: ToolCall) -> None:
        self.calls = list(calls)

    async def chat(self, messages: Any, tools: Any) -> AssistantTurn:
        if not self.calls:
            return AssistantTurn(text="done")
        return AssistantTurn("", (self.calls.pop(0),))


async def _run_loop(
    root: Path, command: str, *, checks: Checks | None = None, **options: Any
) -> list[str]:
    """Run one command with everything on Auto; the calls that asked (all rejected)."""
    asked: list[str] = []

    async def emit(_kind: str, _data: dict[str, Any]) -> None:
        pass

    async def reject(call: ToolCall) -> Decision:
        asked.append(call.arguments["command"])
        return Decision(approved=False)

    async def handler(_workspace: Workspace, _args: dict[str, Any]) -> str:
        return "Exit code: 0\n"

    tool = replace(RUN, handler=handler)
    loop = AgentLoop(
        _Calls(ToolCall("c1", "run_command", {"command": command})),  # type: ignore[arg-type]
        Workspace(root, max_output_chars=1000, command_timeout_s=5),
        emit=emit,
        request_approval=reject,
        max_steps=5,
        tools=(tool,),
        permissions=AUTO,
        checks=checks,
        **options,
    )
    await loop.run("go")
    return asked


@pytest.mark.anyio
async def test_a_shell_change_to_a_file_with_decisions_asks(root: Path) -> None:
    looked_up: list[str] = []

    async def decisions(path: str) -> list[dict[str, str]]:
        looked_up.append(path)
        covered = path == "src/app.py"
        return [{"id": "d1", "title": "t", "body": "b"}] if covered else []

    command = "echo x > src/app.py"
    assert await _run_loop(root, command, decisions=decisions) == [command]
    assert looked_up == ["src/app.py"]
    assert await _run_loop(root, "echo x > other.txt", decisions=decisions) == []


@pytest.mark.anyio
async def test_configured_checks_run_unasked_in_the_loop(root: Path) -> None:
    async def passing(_workspace: Workspace, _args: dict[str, Any]) -> str:
        return "Exit code: 0\n"

    checks = Checks((("test", "./ci.sh"),), replace(RUN, handler=passing))
    # The command changes something, so the checks run before the agent may finish.
    assert await _run_loop(root, "mkdir build", checks=checks) == []
