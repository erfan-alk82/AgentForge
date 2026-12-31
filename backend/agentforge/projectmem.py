"""projectmem integration: preset, approval warnings, outcome recording, workspace setup.

projectmem (https://github.com/riponcm/projectmem) keeps a per-repository event log in
`.projectmem/` and serves it over MCP. AgentForge talks to it as an ordinary MCP server;
it is installed with AgentForge, runs as a separate process and is never imported here.
See docs/guides/projectmem.md and ADR 0014.
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import re
import subprocess
import sys
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from agentforge.agent.roles import Review
from agentforge.agent.tool_base import WarningLookup
from agentforge.errors import AppError
from agentforge.mcp_service import McpServerInput, McpService, McpToolkit, tool_name
from agentforge.memory.text import mask_secrets
from agentforge.models import McpServerRecord, McpToolMode
from agentforge.providers import ToolCall
from agentforge.storage_contract import StorageBackend

if TYPE_CHECKING:
    from agentforge.agent.loop import Emit, RequestApproval

logger = logging.getLogger(__name__)

SERVER_NAME = "projectmem"
SERVER_MODULE = "projectmem.mcp_server"
# Set once the server has been offered, so deleting it is respected on later starts.
DEFAULT_ADDED_SETTING = "projectmem_default_added"
MEMORY_DIR = ".projectmem"
READ_TOOLS = frozenset(
    {
        "start_session",
        "get_instructions",
        "get_summary",
        "get_project_map",
        "get_plan",
        "precheck_file",
        "precheck_files",
        "get_issue",
        "search_events",
        "get_score",
        "get_context",
        "get_global_gotchas",
    }
)
WRITE_TOOLS = frozenset({"log_issue", "record_attempt", "record_fix", "add_decision", "add_note"})

PRECHECK_TOOL = "precheck_file"
PRECHECK_HEADER = "projectmem precheck:"
# The user is waiting for the approval prompt, so a slow server is skipped.
PRECHECK_TIMEOUT_S = 10.0
MAX_WARNING_CHARS = 2000
# projectmem reports its own failures as ordinary tool output with this prefix.
TOOL_ERROR_PREFIX = "projectmem tool error:"
ISSUE_ID = re.compile(r"#(\d+)")
MAX_TITLE_CHARS = 120
MAX_RECORD_CHARS = 280

INIT_TIMEOUT_S = 120.0
# Only create the memory folder: no git hooks, file watcher, CLAUDE.md edits,
# history import or inherited notes unless the user runs `pjm init` themselves.
INIT_FLAGS = (
    "--no-hooks",
    "--no-watch",
    "--no-claude-md",
    "--no-backfill",
    "--no-global",
    "--no-mcp-config",
)
MAX_SUMMARY_BYTES = 256 * 1024
_init_lock = asyncio.Lock()


def is_available() -> bool:
    """Whether projectmem is installed in the backend's Python environment."""
    return importlib.util.find_spec("projectmem") is not None


def _require_installed() -> None:
    if not is_available():
        raise AppError(
            "projectmem_not_installed",
            "projectmem is missing from this installation. Run `uv sync` in backend/ "
            "(or rebuild the Docker image) and restart AgentForge.",
        )


# -- preset ---------------------------------------------------------------


def _preset_mode(tool: str) -> McpToolMode:
    if tool in READ_TOOLS:
        return "auto"
    return "ask" if tool in WRITE_TOOLS else "off"


async def add_preset(mcp: McpService) -> McpServerRecord:
    """Add projectmem as an MCP server: read tools on Auto, write tools on Ask, the rest off."""
    _require_installed()
    server = await mcp.create(
        McpServerInput(
            name=SERVER_NAME,
            command=sys.executable,
            args=["-m", SERVER_MODULE, "--root", "{workspace}"],
            env={},
        )
    )
    try:
        found = await mcp.discover(server.id)
    except AppError:
        await mcp.delete(server.id)  # leave nothing half-configured behind
        raise
    names = [tool.name for tool in found.tools]
    return await mcp.set_modes(
        server.id,
        {name: _preset_mode(name) for name in names},
        {name: name in READ_TOOLS for name in names},
    )


async def ensure_default(mcp: McpService, storage: StorageBackend) -> None:
    """Add the projectmem server the first time AgentForge starts with it installed.

    Never stops AgentForge from starting: a failure is logged and tried again next time.
    """
    if not is_available() or await storage.get_setting(DEFAULT_ADDED_SETTING):
        return
    try:
        if not any(s.name.lower() == SERVER_NAME for s in await mcp.list()):
            await add_preset(mcp)
    except Exception:
        logger.warning("Could not add the projectmem MCP server automatically", exc_info=True)
        return
    await storage.set_setting(DEFAULT_ADDED_SETTING, True)


async def ensure_workspace(toolkit: McpToolkit, root: Path) -> None:
    """Create `.projectmem/` in a task's folder if a projectmem server will serve it.

    Memory is a help, so a failure is logged and the task still starts.
    """
    if not any(SERVER_MODULE in server.args for server in toolkit.servers):
        return
    try:
        async with _init_lock:  # two tasks may start in the same folder at once
            await initialize(root)
    except Exception:
        logger.warning("Could not initialize project memory in %s", root, exc_info=True)


# -- warnings shown with an approval ---------------------------------------


def precheck_warnings(toolkit: McpToolkit) -> WarningLookup | None:
    """A lookup of past trouble with a file, or None if no server can answer.

    AgentForge makes this call by itself, so it is only used when the user has set
    `precheck_file` to Auto and marked it read-only.
    """
    servers = [
        server
        for server in toolkit.servers
        if any(t.name == PRECHECK_TOOL and t.mode == "auto" and t.read_only for t in server.tools)
    ]
    if not servers:
        return None

    async def lookup(path: str) -> list[str]:
        warnings = []
        for server in servers:
            ok, text = await toolkit.call(
                server, PRECHECK_TOOL, {"file_path": path}, timeout_s=PRECHECK_TIMEOUT_S
            )
            if ok and text.startswith(PRECHECK_HEADER):
                warnings.append(text[:MAX_WARNING_CHARS])
        return warnings

    return lookup


# -- outcome recording ------------------------------------------------------


def _one_line(text: str, limit: int) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1] + "…"


class OutcomeRecorder:
    """Writes what happened in one run to the servers that opted in.

    Driven by the supervisor and the approval flow, not by a model. Each write follows
    the tool's mode: Auto runs, Ask waits for approval, Off is skipped. Recording is a
    side job, so a failure is shown in the run's events and never fails the run.
    """

    def __init__(
        self,
        toolkit: McpToolkit,
        root: Path,
        task: str,
        *,
        emit: Emit,
        approve: RequestApproval,
    ) -> None:
        self._toolkit = toolkit
        self._root = root
        self._task = task
        self._emit = emit
        self._approve = approve
        # One projectmem issue per server for this run, opened on first use.
        self._issues: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def sent_back(self, review: Review) -> None:
        reason = "; ".join(review.issues) or review.summary
        summary = _one_line(f"Reviewer sent the work back: {reason}", MAX_RECORD_CHARS)
        async with self._lock:
            for server in self._servers():
                issue = await self._issue(server, "record_attempt")
                if issue:
                    args = {"summary": summary, "outcome": "failed", "issue_id": issue}
                    await self._write(server, "record_attempt", args)

    async def approved(self, review: Review) -> None:
        summary = _one_line(review.summary or f"Completed: {self._task}", MAX_RECORD_CHARS)
        async with self._lock:
            for server in self._servers():
                issue = await self._issue(server, "record_fix")
                if issue:
                    await self._write(server, "record_fix", {"summary": summary, "issue_id": issue})

    async def rejected(self, call: ToolCall, reason: str) -> None:
        summary = _one_line(f"User rejected {call.name}: {reason}", MAX_RECORD_CHARS)
        args: dict[str, Any] = {"summary": summary}
        path = call.arguments.get("path")
        if isinstance(path, str) and path:
            args["location"] = path
        async with self._lock:
            for server in self._servers():
                await self._write(server, "add_note", args)

    def _servers(self) -> tuple[McpServerRecord, ...]:
        if not (self._root / MEMORY_DIR).is_dir():
            return ()  # this workspace has no project memory: nothing to ask about
        return self._toolkit.recording_servers

    async def _issue(self, server: McpServerRecord, then: str) -> str | None:
        """This run's issue on `server`.

        Always opened explicitly: without an id, projectmem attaches attempts and fixes
        to whichever issue happens to be open, which could close an unrelated one.
        """
        if server.id in self._issues:
            return self._issues[server.id]
        if not all(_mode(server, tool) != "off" for tool in ("log_issue", then)):
            return None
        summary = _one_line(self._task, MAX_TITLE_CHARS)
        text = await self._write(server, "log_issue", {"summary": summary})
        match = ISSUE_ID.search(text) if text else None
        if match is None:
            return None
        self._issues[server.id] = match.group(1)
        return match.group(1)

    async def _write(self, server: McpServerRecord, tool: str, args: dict[str, Any]) -> str | None:
        """Call one write tool through the approval model. Returns its output, or None."""
        mode = _mode(server, tool)
        if mode == "off":
            return None
        # The log may be committed and read by teammates (ADR 0044).
        args = {k: mask_secrets(v) if isinstance(v, str) else v for k, v in args.items()}
        call = ToolCall(
            id=f"record-{uuid.uuid4().hex}", name=tool_name(server.name, tool), arguments=args
        )
        await self._emit(
            "tool.call",
            {
                "call_id": call.id,
                "tool": call.name,
                "arguments": args,
                "requires_approval": mode == "ask",
                "approval_reason": "This project memory tool requires review."
                if mode == "ask"
                else None,
                "auto_approved": mode == "auto",
                "preview": None,
            },
        )
        if mode == "ask":
            decision = await self._approve(call)
            if not decision.approved:
                await self._result(call, False, "The user chose not to record this.", True)
                return None
        try:
            ok, text = await self._toolkit.call(server, tool, args)
        except Exception:
            logger.exception("Recording with %s failed", call.name)
            ok, text = False, "Could not record this. See server logs."
        ok = ok and not text.startswith(TOOL_ERROR_PREFIX)
        await self._result(call, ok, text, False)
        return text if ok else None

    async def _result(self, call: ToolCall, ok: bool, output: str, rejected: bool) -> None:
        await self._emit(
            "tool.result",
            {
                "call_id": call.id,
                "tool": call.name,
                "ok": ok,
                "rejected": rejected,
                "output": output,
            },
        )


def _mode(server: McpServerRecord, tool: str) -> McpToolMode:
    return next((t.mode for t in server.tools if t.name == tool), "off")


# -- workspace setup --------------------------------------------------------


@dataclass(frozen=True)
class MemoryStatus:
    available: bool
    initialized: bool
    summary: str | None


def _read_status(root: Path) -> MemoryStatus:
    folder = root / MEMORY_DIR
    if not folder.is_dir():
        return MemoryStatus(is_available(), initialized=False, summary=None)
    path = folder / "summary.md"
    summary = None
    # A repository can contain symlinks; never read a summary from outside it.
    if path.is_file() and path.resolve().is_relative_to(root.resolve()):
        with path.open("rb") as file:
            summary = file.read(MAX_SUMMARY_BYTES).decode("utf-8", errors="replace")
    return MemoryStatus(is_available(), initialized=True, summary=summary)


async def workspace_status(root: Path) -> MemoryStatus:
    return await asyncio.to_thread(_read_status, root)


Runner = Callable[[Path], Awaitable[None]]


async def _run_init(root: Path) -> None:
    command = [sys.executable, "-m", "projectmem.cli", "init", *INIT_FLAGS]
    try:
        done = await asyncio.to_thread(
            subprocess.run,
            command,
            cwd=root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=INIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("pjm init failed to run in %s: %s", root, exc)
        raise AppError("projectmem_init_failed", "`pjm init` could not be run.") from exc
    if done.returncode != 0:
        detail = _one_line(done.stderr or done.stdout, 300)
        raise AppError("projectmem_init_failed", f"`pjm init` failed. {detail}".strip())


async def initialize(root: Path, run: Runner = _run_init) -> MemoryStatus:
    """Create `.projectmem/` in `root` with `pjm init`, at the user's request."""
    _require_installed()
    if not await asyncio.to_thread((root / MEMORY_DIR).exists):
        await run(root)
    return await workspace_status(root)
