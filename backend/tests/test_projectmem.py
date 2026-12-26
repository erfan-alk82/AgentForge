"""projectmem integration: {workspace}, read-only roles, warnings, outcome recording, setup."""

from __future__ import annotations

import json
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge import projectmem
from agentforge.agent.graph import GraphWorkflow, Stage
from agentforge.agent.loop import AgentLoop, Decision
from agentforge.agent.roles import Member, Review, parse_review
from agentforge.agent.tools import CORE_TOOLS
from agentforge.agent.workspace import Workspace
from agentforge.config import Settings
from agentforge.errors import AppError
from agentforge.mcp_service import (
    McpServerInput,
    McpService,
    McpToolkit,
    client_for,
    secrets_of,
)
from agentforge.models import McpServerRecord, McpToolRecord, utcnow
from agentforge.providers import ToolCall
from agentforge.providers.base import AssistantTurn
from agentforge.storage import Storage

FAKE_SERVER = str(Path(__file__).with_name("fake_mcp_server.py"))


def _server(
    modes: dict[str, str] | None = None,
    *,
    read_only: frozenset[str] = frozenset(),
    record: bool = True,
    **fields: Any,
) -> McpServerRecord:
    tools = [
        McpToolRecord(name=name, mode=mode, read_only=name in read_only)
        for name, mode in (modes or {}).items()
    ]
    return McpServerRecord(
        id="pm",
        name="projectmem",
        command=sys.executable,
        tools=tools,
        record_outcomes=record,
        created_at=utcnow(),
        updated_at=utcnow(),
        **fields,
    )


class FakeToolkit(McpToolkit):
    """Records calls instead of starting a server."""

    def __init__(self, server: McpServerRecord, replies: dict[str, tuple[bool, str]]) -> None:
        super().__init__([server], Path.cwd())
        self.replies = replies
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(
        self, server: McpServerRecord, tool: str, args: dict[str, Any], *, timeout_s: float = 0
    ) -> tuple[bool, str]:
        self.calls.append((tool, args))
        return self.replies.get(tool, (True, "ok"))


# -- 1. workspace-aware launch ------------------------------------------------


def test_placeholder_is_resolved_in_args_env_and_cwd(tmp_path: Path) -> None:
    server = _server(args=["--root", "{workspace}"], env={"DB": "{workspace}/x.db"})
    client = client_for(server, tmp_path)
    assert client._args == ["--root", str(tmp_path)]
    assert client._env == {"DB": f"{tmp_path}/x.db"}
    assert client._cwd == str(tmp_path)
    # The stored record is a template and stays one.
    assert server.args == ["--root", "{workspace}"]


def test_servers_without_the_placeholder_are_launched_as_before(tmp_path: Path) -> None:
    client = client_for(_server(args=["--root", "/fixed"]), tmp_path)
    assert client._args == ["--root", "/fixed"]
    assert client._cwd is None


def test_a_value_that_is_only_the_placeholder_is_not_scrubbed(tmp_path: Path) -> None:
    server = _server(env={"PROJECTMEM_ROOT": "{workspace}", "TOKEN": "s3cret"})
    assert secrets_of(server, tmp_path) == ["s3cret", "s3cret"]


@pytest.mark.anyio
async def test_discovery_works_for_a_placeholder_server(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "db.sqlite")
    service = McpService(storage)
    try:
        created = await service.create(
            McpServerInput(
                name="fake", command=sys.executable, args=[FAKE_SERVER, "{workspace}"], env={}
            )
        )
        found = await service.discover(created.id)
        assert [t.name for t in found.tools] == ["echo", "leak"]
    finally:
        storage.close()


# -- 2. read-only tools -------------------------------------------------------


@pytest.fixture
def service(tmp_path: Path) -> Iterator[McpService]:
    storage = Storage(tmp_path / "mcp.db")
    yield McpService(storage)
    storage.close()


@pytest.mark.anyio
async def test_read_only_flag_is_off_by_default_and_survives_rediscovery(
    service: McpService,
) -> None:
    created = await service.create(
        McpServerInput(name="fake", command=sys.executable, args=[FAKE_SERVER], env={})
    )
    found = await service.discover(created.id)
    assert [t.read_only for t in found.tools] == [False, False]
    await service.set_modes(created.id, {"echo": "auto"}, {"echo": True})
    again = await service.discover(created.id)
    assert {t.name: (t.mode, t.read_only) for t in again.tools} == {
        "echo": ("auto", True),
        "leak": ("off", False),
    }
    with pytest.raises(AppError, match="Unknown tools"):
        await service.set_modes(created.id, {}, {"nope": True})


@pytest.mark.parametrize("role", ["planner", "reviewer"])
def test_read_only_roles_get_only_marked_mcp_tools(role: str) -> None:
    toolkit = McpToolkit(
        [_server({"get_summary": "auto", "add_note": "ask"}, read_only=frozenset({"get_summary"}))],
        Path.cwd(),
    )
    member = Member(provider=None, tools=(*CORE_TOOLS, *toolkit.tools))  # type: ignore[arg-type]
    names = {t.name for t in member.tools_for(role)}
    assert "mcp_projectmem_get_summary" in names
    assert "mcp_projectmem_add_note" not in names
    assert "write_file" not in names and "read_file" in names


def test_marked_tools_do_not_replace_the_default_read_tools() -> None:
    toolkit = McpToolkit(
        [_server({"get_summary": "auto"}, read_only=frozenset({"get_summary"}))], Path.cwd()
    )
    member = Member(provider=None, tools=toolkit.tools)  # type: ignore[arg-type]
    names = {t.name for t in member.tools_for("planner")}
    assert {"read_file", "mcp_projectmem_get_summary"} <= names


@pytest.mark.sqlite_only
@pytest.mark.anyio
async def test_record_outcomes_is_added_to_an_older_database(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE mcp_servers (id TEXT PRIMARY KEY, name TEXT NOT NULL,"
            " command TEXT NOT NULL, args TEXT NOT NULL DEFAULT '[]',"
            " env TEXT NOT NULL DEFAULT '{}',"
            " enabled INTEGER NOT NULL DEFAULT 1, tools TEXT NOT NULL DEFAULT '[]',"
            " last_error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO mcp_servers VALUES ('a', 'old', 'x', '[]', '{}', 1, ?, NULL, ?, ?)",
            (
                json.dumps([{"name": "t", "mode": "ask"}]),
                utcnow().isoformat(),
                utcnow().isoformat(),
            ),
        )
    conn.close()
    storage = Storage(path)
    try:
        server = await storage.get_mcp_server("a")
        assert server is not None and server.record_outcomes is False
    finally:
        storage.close()


# -- 3. warnings with the approval --------------------------------------------


def _precheck_toolkit(
    reply: tuple[bool, str], mode: str = "auto", marked: bool = True
) -> FakeToolkit:
    flags = frozenset({"precheck_file"}) if marked else frozenset()
    return FakeToolkit(_server({"precheck_file": mode}, read_only=flags), {"precheck_file": reply})


@pytest.mark.anyio
async def test_precheck_returns_warnings() -> None:
    text = "projectmem precheck: a.py\n  [WARN] 1 unresolved issue on this file"
    toolkit = _precheck_toolkit((True, text))
    lookup = projectmem.precheck_warnings(toolkit)
    assert lookup is not None
    assert await lookup("a.py") == [text]
    assert toolkit.calls == [("precheck_file", {"file_path": "a.py"})]


@pytest.mark.parametrize(
    "reply",
    [
        (True, "a.py: no warnings. Safe to modify."),
        (True, "projectmem tool error: ResolutionError: no .projectmem/"),
        (False, "The MCP server stopped."),
    ],
)
@pytest.mark.anyio
async def test_precheck_shows_nothing_without_warnings(reply: tuple[bool, str]) -> None:
    lookup = projectmem.precheck_warnings(_precheck_toolkit(reply))
    assert lookup is not None
    assert await lookup("a.py") == []


@pytest.mark.parametrize(("mode", "marked"), [("ask", True), ("off", True), ("auto", False)])
def test_precheck_needs_an_auto_read_only_tool(mode: str, marked: bool) -> None:
    assert projectmem.precheck_warnings(_precheck_toolkit((True, ""), mode, marked)) is None


class ScriptedProvider:
    """Calls write_file once, then finishes."""

    def __init__(self) -> None:
        self.turns = 0

    async def chat(self, messages: Any, tools: Any) -> AssistantTurn:
        self.turns += 1
        if self.turns > 1:
            return AssistantTurn(text="done")
        call = ToolCall(id="c1", name="write_file", arguments={"path": "a.py", "content": "x"})
        return AssistantTurn(text="", tool_calls=(call,))


@pytest.mark.anyio
async def test_approval_carries_warnings_and_a_rejection_note_reaches_the_hook(
    tmp_path: Path,
) -> None:
    events: list[tuple[str, dict[str, Any]]] = []
    notes: list[tuple[str, str]] = []

    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append((kind, data))

    async def reject(_call: ToolCall) -> Decision:
        # The warning must already be in front of the user when they are asked.
        call = next(data for kind, data in events if kind == "tool.call")
        assert call["warnings"] == ["past trouble with a.py"]
        return Decision(approved=False, reason="  keep this file  ")

    async def warnings(path: str) -> list[str]:
        return [f"past trouble with {path}"]

    async def on_rejected(call: ToolCall, reason: str) -> None:
        notes.append((call.name, reason))

    loop = AgentLoop(
        ScriptedProvider(),  # type: ignore[arg-type]
        Workspace(tmp_path, max_output_chars=10_000, command_timeout_s=5),
        emit=emit,
        request_approval=reject,
        max_steps=3,
        warnings=warnings,
        on_rejected=on_rejected,
    )
    assert await loop.run("write it") == "done"
    assert notes == [("write_file", "keep this file")]
    assert not (tmp_path / "a.py").exists()


@pytest.mark.anyio
async def test_a_failing_warning_lookup_does_not_block_the_approval(tmp_path: Path) -> None:
    asked: list[str] = []

    async def emit(kind: str, data: dict[str, Any]) -> None:
        assert "warnings" not in data

    async def approve(call: ToolCall) -> Decision:
        asked.append(call.name)
        return Decision(approved=True)

    async def broken(_path: str) -> list[str]:
        raise RuntimeError("boom")

    loop = AgentLoop(
        ScriptedProvider(),  # type: ignore[arg-type]
        Workspace(tmp_path, max_output_chars=10_000, command_timeout_s=5),
        emit=emit,
        request_approval=approve,
        max_steps=3,
        warnings=broken,
    )
    assert await loop.run("write it") == "done"
    assert asked == ["write_file"]


# -- 4. outcome recording -----------------------------------------------------

ALL_AUTO = dict.fromkeys(projectmem.WRITE_TOOLS, "auto")
OPENED = {"log_issue": (True, "Logged issue #0007 → repo")}


def _recorder(
    root: Path,
    modes: dict[str, str],
    *,
    record: bool = True,
    approve: bool = True,
    replies: dict[str, tuple[bool, str]] | None = None,
) -> tuple[projectmem.OutcomeRecorder, FakeToolkit, list[str]]:
    toolkit = FakeToolkit(_server(modes, record=record), {**OPENED, **(replies or {})})
    asked: list[str] = []

    async def emit(_kind: str, _data: dict[str, Any]) -> None:
        pass

    async def decide(call: ToolCall) -> Decision:
        asked.append(call.name)
        return Decision(approved=approve)

    recorder = projectmem.OutcomeRecorder(toolkit, root, "Fix login", emit=emit, approve=decide)
    return recorder, toolkit, asked


@pytest.fixture
def memory_root(tmp_path: Path) -> Path:
    (tmp_path / ".projectmem").mkdir()
    return tmp_path


@pytest.mark.anyio
async def test_send_back_then_approval_use_the_same_issue(memory_root: Path) -> None:
    recorder, toolkit, asked = _recorder(memory_root, ALL_AUTO)
    await recorder.sent_back(Review(verdict="revise", issues=["no test", "typo"]))
    await recorder.approved(Review(verdict="approve", summary="Added the test"))
    assert toolkit.calls == [
        ("log_issue", {"summary": "Fix login"}),
        (
            "record_attempt",
            {
                "summary": "Reviewer sent the work back: no test; typo",
                "outcome": "failed",
                "issue_id": "0007",
            },
        ),
        ("record_fix", {"summary": "Added the test", "issue_id": "0007"}),
    ]
    assert asked == []


@pytest.mark.anyio
async def test_a_rejection_note_is_recorded_for_the_file(memory_root: Path) -> None:
    recorder, toolkit, _ = _recorder(memory_root, ALL_AUTO)
    call = ToolCall(id="c", name="edit_file", arguments={"path": "src/a.py"})
    await recorder.rejected(call, "use the helper")
    assert toolkit.calls == [
        ("add_note", {"summary": "User rejected edit_file: use the helper", "location": "src/a.py"})
    ]


@pytest.mark.anyio
async def test_credentials_are_masked_before_they_reach_the_shared_log(memory_root: Path) -> None:
    recorder, toolkit, _ = _recorder(memory_root, ALL_AUTO)
    call = ToolCall(id="c", name="edit_file", arguments={"path": "src/a.py"})
    await recorder.rejected(call, "do not hardcode API_KEY=abc123def456")
    [(_, args)] = toolkit.calls
    assert "abc123def456" not in args["summary"]


@pytest.mark.anyio
async def test_write_tools_on_ask_wait_for_approval(memory_root: Path) -> None:
    modes = dict.fromkeys(projectmem.WRITE_TOOLS, "ask")
    recorder, toolkit, asked = _recorder(memory_root, modes)
    await recorder.approved(Review(verdict="approve"))
    assert asked == ["mcp_projectmem_log_issue", "mcp_projectmem_record_fix"]
    assert [name for name, _ in toolkit.calls] == ["log_issue", "record_fix"]


@pytest.mark.anyio
async def test_declining_to_record_writes_nothing(memory_root: Path) -> None:
    modes = dict.fromkeys(projectmem.WRITE_TOOLS, "ask")
    recorder, toolkit, asked = _recorder(memory_root, modes, approve=False)
    await recorder.approved(Review(verdict="approve"))
    assert asked == ["mcp_projectmem_log_issue"]
    assert toolkit.calls == []


@pytest.mark.parametrize(
    "modes",
    [{**ALL_AUTO, "log_issue": "off"}, {**ALL_AUTO, "record_fix": "off"}, {}],
)
@pytest.mark.anyio
async def test_no_fix_is_recorded_if_a_needed_tool_is_off(
    memory_root: Path, modes: dict[str, str]
) -> None:
    recorder, toolkit, _ = _recorder(memory_root, modes)
    await recorder.approved(Review(verdict="approve"))
    assert toolkit.calls == []


@pytest.mark.anyio
async def test_no_issue_id_means_no_fix(memory_root: Path) -> None:
    replies = {"log_issue": (True, "projectmem tool error: ProjectMemError: see #0001")}
    recorder, toolkit, _ = _recorder(memory_root, ALL_AUTO, replies=replies)
    await recorder.approved(Review(verdict="approve"))
    assert [name for name, _ in toolkit.calls] == ["log_issue"]


@pytest.mark.anyio
async def test_recording_is_opt_in(memory_root: Path) -> None:
    recorder, toolkit, _ = _recorder(memory_root, ALL_AUTO, record=False)
    await recorder.approved(Review(verdict="approve"))
    assert toolkit.calls == []


@pytest.mark.anyio
async def test_nothing_is_recorded_without_a_memory_folder(tmp_path: Path) -> None:
    recorder, toolkit, asked = _recorder(tmp_path, ALL_AUTO)
    await recorder.approved(Review(verdict="approve"))
    assert toolkit.calls == [] and asked == []


class ReviewingProvider:
    """Answers each reviewer turn with the next scripted reply, everything else with text."""

    def __init__(self, reviews: list[str]) -> None:
        self.reviews = reviews

    async def chat(self, messages: Any, tools: Any) -> AssistantTurn:
        if "Role: REVIEWER" in messages[0].content:
            return AssistantTurn(text=self.reviews.pop(0))
        return AssistantTurn(text="did it")


class Outcomes:
    def __init__(self) -> None:
        self.seen: list[str] = []

    async def sent_back(self, review: Review) -> None:
        self.seen.append("sent_back")

    async def approved(self, review: Review) -> None:
        self.seen.append("approved")


APPROVE = '{"verdict": "approve", "summary": "fine"}'
REVISE = '{"verdict": "revise", "summary": "no", "issues": ["missing test"]}'


@pytest.mark.parametrize(
    ("reviews", "expected"),
    [
        ([APPROVE], ["approved"]),
        ([REVISE, APPROVE], ["sent_back", "approved"]),
        ([REVISE, REVISE], ["sent_back"]),
        (["this is not a review"], []),
    ],
)
@pytest.mark.anyio
async def test_the_supervisor_reports_outcomes(
    tmp_path: Path, reviews: list[str], expected: list[str]
) -> None:
    async def emit(_kind: str, _data: dict[str, Any]) -> None:
        pass

    async def approve(_call: ToolCall) -> Decision:
        return Decision(approved=True)

    member = Member(provider=ReviewingProvider(reviews))  # type: ignore[arg-type]
    stages = [
        Stage(id="e", role="executor", name="Executor", member=member),
        Stage(id="r", role="reviewer", name="Reviewer", member=member),
    ]
    outcomes = Outcomes()
    workflow = GraphWorkflow(
        stages,
        [("e", "r")],
        Workspace(tmp_path, max_output_chars=10_000, command_timeout_s=5),
        emit=emit,
        request_approval=approve,
        outcomes=outcomes,
    )
    await workflow.run("do it")
    assert outcomes.seen == expected


def test_an_unusable_review_is_marked_as_assumed() -> None:
    assert parse_review("nonsense").fallback
    assert not parse_review(APPROVE).fallback
    assert "fallback" not in parse_review(APPROVE).model_dump()


# -- 5. setup -----------------------------------------------------------------


@pytest.mark.anyio
async def test_preset_sets_modes_and_read_only_flags(
    service: McpService, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = ["get_summary", "precheck_file", "record_fix", "add_note", "list_projects"]

    async def discover(server_id: str) -> McpServerRecord:
        server = await service.get(server_id)
        tools = [McpToolRecord(name=name) for name in names]
        return await service._storage.save_mcp_server(server.model_copy(update={"tools": tools}))

    monkeypatch.setattr(projectmem, "is_available", lambda: True)
    monkeypatch.setattr(service, "discover", discover)
    server = await projectmem.add_preset(service)
    assert server.args == ["-m", "projectmem.mcp_server", "--root", "{workspace}"]
    assert not server.record_outcomes
    assert {t.name: (t.mode, t.read_only) for t in server.tools} == {
        "get_summary": ("auto", True),
        "precheck_file": ("auto", True),
        "record_fix": ("ask", False),
        "add_note": ("ask", False),
        "list_projects": ("off", False),
    }


@pytest.mark.anyio
async def test_a_preset_that_cannot_start_is_not_kept(
    service: McpService, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def discover(_server_id: str) -> McpServerRecord:
        raise AppError("mcp_discover_failed", "nope")

    monkeypatch.setattr(projectmem, "is_available", lambda: True)
    monkeypatch.setattr(service, "discover", discover)
    with pytest.raises(AppError, match="nope"):
        await projectmem.add_preset(service)
    assert await service.list() == []


@pytest.mark.anyio
async def test_preset_explains_how_to_install(
    service: McpService, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(projectmem, "is_available", lambda: False)
    with pytest.raises(AppError, match="uv sync"):
        await projectmem.add_preset(service)


@pytest.mark.anyio
async def test_initialize_runs_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runs: list[Path] = []

    async def run(root: Path) -> None:
        runs.append(root)
        (root / ".projectmem").mkdir()
        (root / ".projectmem" / "summary.md").write_text("# Summary", encoding="utf-8")

    monkeypatch.setattr(projectmem, "is_available", lambda: True)
    status = await projectmem.initialize(tmp_path, run)
    assert status.initialized and status.summary == "# Summary"
    await projectmem.initialize(tmp_path, run)
    assert runs == [tmp_path]


@pytest.mark.anyio
async def test_summary_symlinked_outside_the_workspace_is_not_read(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / ".projectmem").mkdir(parents=True)
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    try:
        (root / ".projectmem" / "summary.md").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are not available")
    assert (await projectmem.workspace_status(root)).summary is None


def test_workspace_api_reports_project_memory(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    created = client.post("/api/v1/workspaces", json={"path": str(folder), "name": "project"})
    assert created.status_code == 201, created.text
    url = f"/api/v1/workspaces/{created.json()['id']}/projectmem"
    assert client.get(url).json()["initialized"] is False

    monkeypatch.setattr(projectmem, "is_available", lambda: False)
    refused = client.post(url)
    assert refused.status_code == 400
    assert not (folder / ".projectmem").exists()


@pytest.fixture
def storage(tmp_path: Path) -> Iterator[Storage]:
    store = Storage(tmp_path / "default.db")
    yield store
    store.close()


def _fake_discovery(service: McpService, monkeypatch: pytest.MonkeyPatch) -> None:
    async def discover(server_id: str) -> McpServerRecord:
        server = await service.get(server_id)
        tools = [McpToolRecord(name="get_summary"), McpToolRecord(name="record_fix")]
        return await service._storage.save_mcp_server(server.model_copy(update={"tools": tools}))

    monkeypatch.setattr(projectmem, "is_available", lambda: True)
    monkeypatch.setattr(service, "discover", discover)


@pytest.mark.anyio
async def test_the_server_is_added_on_first_start(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    mcp = McpService(storage)
    _fake_discovery(mcp, monkeypatch)
    await projectmem.ensure_default(mcp, storage)
    [server] = await mcp.list()
    assert server.enabled and not server.record_outcomes
    assert {t.name: t.mode for t in server.tools} == {"get_summary": "auto", "record_fix": "ask"}


@pytest.mark.anyio
async def test_a_deleted_server_is_not_added_again(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    mcp = McpService(storage)
    _fake_discovery(mcp, monkeypatch)
    await projectmem.ensure_default(mcp, storage)
    [server] = await mcp.list()
    await mcp.delete(server.id)
    await projectmem.ensure_default(mcp, storage)
    assert await mcp.list() == []


@pytest.mark.anyio
async def test_an_existing_server_is_left_alone(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    mcp = McpService(storage)
    mine = await mcp.create(McpServerInput(name="projectmem", command="mine", args=[], env={}))
    monkeypatch.setattr(projectmem, "is_available", lambda: True)
    await projectmem.ensure_default(mcp, storage)
    assert await mcp.list() == [mine]


@pytest.mark.anyio
async def test_a_failed_first_start_is_retried(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    mcp = McpService(storage)

    async def broken(_server_id: str) -> McpServerRecord:
        raise AppError("mcp_discover_failed", "nope")

    with monkeypatch.context() as patch:
        patch.setattr(projectmem, "is_available", lambda: True)
        patch.setattr(mcp, "discover", broken)
        await projectmem.ensure_default(mcp, storage)
    assert await mcp.list() == []
    _fake_discovery(mcp, monkeypatch)
    await projectmem.ensure_default(mcp, storage)
    assert len(await mcp.list()) == 1


@pytest.mark.anyio
async def test_nothing_is_added_when_projectmem_is_missing(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(projectmem, "is_available", lambda: False)
    mcp = McpService(storage)
    await projectmem.ensure_default(mcp, storage)
    assert await mcp.list() == []
    assert not await storage.get_setting(projectmem.DEFAULT_ADDED_SETTING)


@pytest.mark.parametrize(
    ("args", "expected"),
    [(["-m", "projectmem.mcp_server", "--root", "{workspace}"], 1), (["other.py"], 0)],
)
@pytest.mark.anyio
async def test_a_task_folder_is_initialized_only_for_a_projectmem_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str], expected: int
) -> None:
    roots: list[Path] = []

    async def initialize(root: Path) -> None:
        roots.append(root)

    monkeypatch.setattr(projectmem, "initialize", initialize)
    await projectmem.ensure_workspace(McpToolkit([_server(args=args)], tmp_path), tmp_path)
    assert len(roots) == expected


@pytest.mark.anyio
async def test_a_failed_init_does_not_stop_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def initialize(_root: Path) -> None:
        raise AppError("projectmem_init_failed", "read-only folder")

    monkeypatch.setattr(projectmem, "initialize", initialize)
    server = _server(args=["-m", "projectmem.mcp_server"])
    await projectmem.ensure_workspace(McpToolkit([server], tmp_path), tmp_path)


def test_auto_setup_is_on_by_default_and_can_be_turned_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTFORGE_PROJECTMEM", raising=False)
    assert Settings.from_env().projectmem_auto
    monkeypatch.setenv("AGENTFORGE_PROJECTMEM", "0")
    assert not Settings.from_env().projectmem_auto


def test_preset_api_reports_availability(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(projectmem, "is_available", lambda: False)
    assert client.get("/api/v1/mcp/presets/projectmem").json() == {"available": False}
    assert client.post("/api/v1/mcp/presets/projectmem").status_code == 400
