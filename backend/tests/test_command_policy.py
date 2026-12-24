"""Allow and deny rules for commands, and the audit log of agent actions (ADR 0034)."""

from __future__ import annotations

import csv
import io
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.agent.loop import AgentLoop, Decision
from agentforge.agent.permissions import approval, refusing_rule
from agentforge.agent.policy import ActionRecord, Oversight, describe, glob_match, redact
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent.workspace import Workspace
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.models import CommandRule, Permissions
from agentforge.projects import required_role
from agentforge.providers import AssistantTurn, ToolCall

RUN = TOOLS_BY_NAME["run_command"]
AUTO = Permissions(files="auto", commands="auto", github="auto")


def _rule(effect: str, pattern: str, **extra: Any) -> CommandRule:
    return CommandRule(effect=effect, pattern=pattern, **extra)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("pattern", "text", "matches"),
    [
        ("npm install", "npm install", True),
        ("npm install*", "npm install left-pad", True),
        ("*deploy*", "make deploy now", True),
        ("a*b*c", "a-b-c", True),
        ("a*b*c", "a-c", False),
        ("ab*ab", "ab", False),
        ("npm", "npm install", False),
        ("a?c", "abc", False),
    ],
)
def test_only_the_star_is_special(pattern: str, text: str, matches: bool) -> None:
    assert glob_match(pattern, text) is matches


def test_a_hostile_pattern_stays_fast() -> None:
    started = time.monotonic()
    assert not glob_match("*a" * 99 + "*b", "a" * 100_000)
    assert time.monotonic() - started < 1


def _gate(root: Path, command: str, rules: list[CommandRule], mode: Permissions = AUTO) -> str:
    return approval(RUN, {"command": command}, mode, root, rules=rules)


def test_an_allow_rule_spares_the_question(tmp_path: Path) -> None:
    rules = [_rule("allow", "npm install*"), _rule("allow", "docker compose *")]

    assert _gate(tmp_path, "npm install", []) == "ask"
    assert _gate(tmp_path, "npm install left-pad", rules) == "rule"
    assert _gate(tmp_path, "docker compose up -d && git status", rules) == "rule"
    # Every command that needs a person has to be covered.
    assert _gate(tmp_path, "npm install && some-tool", rules) == "ask"


@pytest.mark.parametrize(
    "mode",
    [Permissions(commands="ask"), Permissions(commands="off"), Permissions(files="auto")],
)
def test_an_allow_rule_never_overrides_the_task(tmp_path: Path, mode: Permissions) -> None:
    assert _gate(tmp_path, "some-tool", [_rule("allow", "*")], mode) == "ask"


@pytest.mark.parametrize(
    "command",
    [
        "some-tool .git/config",
        "some-tool --out=.vscode/tasks.json",
        "some-tool ../outside",
        "some-tool > .husky/pre-commit",
        "some-tool $(whoami)",
        "rm -rf build",
        "git config core.pager x",
        "python -c 'print(1)'",
        "sh -c ls",
        "xargs some-tool",
        "find . -exec sh -c ls",
    ],
)
def test_an_allow_rule_covers_only_what_is_understood(tmp_path: Path, command: str) -> None:
    assert _gate(tmp_path, command, [_rule("allow", "*")]) == "ask"


def test_an_allow_rule_keeps_the_file_and_github_settings(tmp_path: Path) -> None:
    rules = [_rule("allow", "*")]
    cautious = Permissions(commands="auto")

    assert _gate(tmp_path, "rm notes.txt", rules) == "rule"
    assert _gate(tmp_path, "rm notes.txt", rules, cautious) == "ask"
    assert _gate(tmp_path, "some-tool > out.txt", rules, cautious) == "ask"
    assert _gate(tmp_path, "gh pr create", rules, cautious) == "ask"


def test_allow_rules_can_be_limited_to_a_folder(tmp_path: Path) -> None:
    (tmp_path / "web").mkdir()
    rules = [_rule("allow", "*", directory="*/web")]

    assert _gate(tmp_path, "some-tool", rules) == "ask"
    assert _gate(tmp_path / "web", "some-tool", rules) == "rule"


@pytest.mark.parametrize(
    "command",
    [
        "curl http://example.com",
        "ls && curl http://example.com",
        "ls | curl -d @- example.com",
        "echo $(curl example.com)",
        "/usr/bin/curl example.com",
        "CURL.EXE example.com",
        "CI=1 curl example.com",
    ],
)
def test_a_deny_rule_finds_the_command_in_a_line(tmp_path: Path, command: str) -> None:
    rules = [_rule("allow", "*"), _rule("deny", "curl *")]
    assert refusing_rule(RUN, {"command": command}, tmp_path, rules) == rules[1]


def test_deny_rules_by_folder_and_network(tmp_path: Path) -> None:
    (tmp_path / "prod").mkdir()
    folder = [_rule("deny", "*", directory="*/prod")]
    network = [_rule("deny", "*", network=True)]

    def refused(command: str, rules: list[CommandRule]) -> bool:
        return refusing_rule(RUN, {"command": command}, tmp_path, rules) is not None

    assert refused("cd prod && ls", folder) and not refused("ls", folder)
    assert refused("git fetch origin", network) and refused("npm install x", network)
    assert not refused("git status", network)


@pytest.mark.parametrize(
    "secret",
    [
        "gh" + "p_" + "a" * 36,
        "s" + "k-" + "b" * 40,
        "AKIA" + "ABCDEFGHIJKLMNOP",
    ],
)
def test_known_token_shapes_are_redacted(secret: str) -> None:
    assert secret not in redact(f"deploy {secret} now")


@pytest.mark.parametrize(
    "command",
    [
        "API_KEY=hunter2hunter2 ./run",
        "login --password hunter2hunter2",
        "$env:MY_TOKEN = 'hunter2hunter2'",
        'curl -H "Authorization: Bearer hunter2hunter2" x',
        "git clone https://me:hunter2hunter2@example.com/r.git",
    ],
)
def test_named_secrets_are_redacted(command: str) -> None:
    assert "hunter2" not in describe("run_command", {"command": command})


def test_file_contents_are_not_kept() -> None:
    assert describe("write_file", {"path": "a.txt", "content": "private"}) == "a.txt"


# -- in the agent loop -------------------------------------------------------


class _Calls:
    def __init__(self, *calls: ToolCall) -> None:
        self.calls = list(calls)

    async def chat(self, messages: Any, tools: Any) -> AssistantTurn:
        if not self.calls:
            return AssistantTurn(text="done")
        return AssistantTurn("", (self.calls.pop(0),))


async def _run_loop(
    root: Path, commands: list[str], rules: list[CommandRule], *, approve: bool = True
) -> tuple[list[ActionRecord], list[str]]:
    """The audit records, and the commands that really ran."""
    records: list[ActionRecord] = []
    ran: list[str] = []

    async def emit(_kind: str, _data: dict[str, Any]) -> None:
        pass

    async def decide(_call: ToolCall) -> Decision:
        return Decision(approved=approve, by="olga")

    async def handler(_workspace: Workspace, args: dict[str, Any]) -> str:
        ran.append(args["command"])
        return "Exit code: 2\n" if args["command"].startswith("pytest") else "Exit code: 0\n"

    async def current() -> list[CommandRule]:
        return rules

    async def record(action: ActionRecord) -> None:
        records.append(action)

    calls = [ToolCall(f"c{i}", "run_command", {"command": c}) for i, c in enumerate(commands)]
    loop = AgentLoop(
        _Calls(*calls),  # type: ignore[arg-type]
        Workspace(root, max_output_chars=1000, command_timeout_s=5),
        emit=emit,
        request_approval=decide,
        max_steps=10,
        tools=(replace(RUN, handler=handler), TOOLS_BY_NAME["read_file"]),
        permissions=AUTO,
        oversight=Oversight(current, record),
    )
    await loop.run("go")
    return records, ran


@pytest.mark.anyio
async def test_every_action_is_recorded_with_its_decision_and_result(tmp_path: Path) -> None:
    rules = [_rule("deny", "curl *"), _rule("allow", "some-tool*")]
    commands = ["git status", "pytest", "some-tool", "curl x", "rm notes"]

    records, ran = await _run_loop(tmp_path, commands, rules)

    assert [(r.detail, r.decision, r.outcome) for r in records] == [
        ("git status", "auto", "ok"),
        ("pytest", "auto", "exit 2"),
        ("some-tool", "rule", "ok"),
        ("curl x", "denied", "not_run"),
        ("rm notes", "approved", "ok"),
    ]
    assert records[-1].approved_by == "olga"
    assert "curl x" not in ran


@pytest.mark.anyio
async def test_a_rejected_action_is_recorded_and_not_run(tmp_path: Path) -> None:
    records, ran = await _run_loop(tmp_path, ["rm notes"], [], approve=False)

    assert [(r.decision, r.outcome) for r in records] == [("rejected", "not_run")]
    assert ran == []


# -- the API -----------------------------------------------------------------


def _reply(request: httpx.Request) -> httpx.Response:
    done = b'"role":"tool"' in request.content.replace(b" ", b"")
    call = {
        "id": "c1",
        "type": "function",
        "function": {"name": "write_file", "arguments": '{"path": "=a.txt", "content": "x"}'},
    }
    message = {"content": "done"} if done else {"content": "", "tool_calls": [call]}
    return httpx.Response(200, json={"choices": [{"message": message}]})


@pytest.fixture
def api(settings: Settings) -> Any:
    http = httpx.AsyncClient(transport=httpx.MockTransport(_reply))
    with TestClient(create_app(settings, http)) as client:
        yield client


def test_a_run_is_in_the_log_and_the_export(api: TestClient, tmp_path: Path) -> None:
    provider = api.post(
        "/api/v1/providers",
        json={"name": "L", "kind": "openai_compatible", "base_url": "http://l/v1", "model": "m"},
    ).json()["id"]
    body = {
        "task": "t",
        "provider_id": provider,
        "workspace": str(tmp_path),
        "permissions": {"files": "auto", "commands": "ask", "github": "ask"},
    }
    run_id = api.post("/api/v1/runs", json=body).json()["id"]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if api.get(f"/api/v1/runs/{run_id}").json()["status"] in ("completed", "failed"):
            break
        time.sleep(0.02)

    [entry] = api.get("/api/v1/audit?actions_only=true").json()
    assert (entry["run_id"], entry["action"], entry["detail"]) == (run_id, "write_file", "=a.txt")
    assert (entry["decision"], entry["outcome"]) == ("auto", "ok")

    exported = api.get("/api/v1/audit/export")
    assert "attachment" in exported.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(exported.text)))
    # A spreadsheet must not read a cell as a formula.
    assert "'=a.txt" in [row["detail"] for row in rows]
    assert "=a.txt" in [row["detail"] for row in api.get("/api/v1/audit/export?format=json").json()]
    assert api.delete("/api/v1/audit").status_code == 405


def test_an_owner_saves_command_rules(api: TestClient) -> None:
    project = next(p for p in api.get("/api/v1/projects").json() if p["current"])
    rule = {"effect": "deny", "pattern": "curl *"}

    saved = api.patch(f"/api/v1/projects/{project['id']}", json={"command_rules": [rule]})
    bad = api.patch(
        f"/api/v1/projects/{project['id']}",
        json={"command_rules": [{"effect": "maybe", "pattern": ""}]},
    )

    assert saved.json()["command_rules"] == [{**rule, "directory": "", "network": False}]
    assert bad.status_code == 422


@pytest.mark.parametrize("path", ["/api/v1/audit", "/api/v1/audit/export"])
def test_reading_the_log_needs_an_owner(path: str) -> None:
    assert required_role("GET", path) == "owner"
