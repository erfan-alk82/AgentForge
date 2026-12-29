"""Workspace-scoped file and command operations used by agent tools.

Every path is resolved and checked against the workspace root, so `..`,
absolute paths and symlinks cannot reach outside it. Commands run in the
workspace directory under the user's account: this is NOT a sandbox, which
is why the tool layer requires human approval before each command. A command
and what it started are stopped together on timeout or cancel (process_tree.py).
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentforge.agent.edits import apply_edit, unified_diff
from agentforge.agent.errors import WorkspaceError
from agentforge.agent.process_tree import ProcessTree
from agentforge.agent.scan import FoundFiles, PythonScanner, Scanner
from agentforge.agent.search import (
    PythonSearchEngine,
    SearchEngine,
    SearchQuery,
    SearchResult,
)

__all__ = ["CommandResult", "Workspace", "WorkspaceError", "validate_workspace_root"]

MAX_LIST_ENTRIES = 200
MAX_READ_BYTES = 512_000
BINARY_SNIFF_BYTES = 8192


@dataclass(frozen=True)
class CommandResult:
    exit_code: int | None
    output: str
    timed_out: bool


def validate_workspace_root(raw: str, *, create: bool) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise WorkspaceError("Workspace must be an absolute path.")
    path = path.resolve()
    if path.parent == path:
        raise WorkspaceError("A filesystem root cannot be used as a workspace.")
    if create:
        path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        raise WorkspaceError("Workspace directory does not exist.")
    return path


class Workspace:
    def __init__(
        self,
        root: Path,
        *,
        max_output_chars: int,
        command_timeout_s: float,
        search_engine: SearchEngine | None = None,
        scanner: Scanner | None = None,
        github: Any = None,
        repos: Any = None,
        always_ask: bool = False,
    ) -> None:
        self.root = root.resolve()
        self._max_output_chars = max_output_chars
        self._command_timeout_s = command_timeout_s
        self._search_engine: SearchEngine = search_engine or PythonSearchEngine()
        self._scanner: Scanner = scanner or PythonScanner()
        # Integration clients used by integration tools (e.g. GitHubClient); None if absent.
        self.github = github
        # The project's connected repositories (repos.Repositories), if any.
        self.repos = repos
        # A task nobody started by hand (#207): every changing action waits for a person.
        self.always_ask = always_ask

    @property
    def command_timeout_s(self) -> float:
        return self._command_timeout_s

    async def search(self, query: SearchQuery) -> SearchResult:
        return await asyncio.to_thread(self._search_engine.search, self.root, query)

    async def find_files(self, pattern: str, max_results: int) -> FoundFiles:
        return await asyncio.to_thread(
            lambda: self._scanner.find(self.root, pattern, max_results=max_results)
        )

    def resolve(self, relative: str) -> Path:
        candidate = (self.root / relative).resolve()
        if candidate != self.root and not candidate.is_relative_to(self.root):
            raise WorkspaceError(f"Path '{relative}' is outside the workspace.")
        return candidate

    def display(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() or "."

    async def list_directory(self, relative: str = ".") -> str:
        return await asyncio.to_thread(self._list_directory, relative)

    async def read_file(self, relative: str) -> str:
        return await asyncio.to_thread(self._read_file, relative)

    async def write_file(self, relative: str, content: str) -> str:
        return await asyncio.to_thread(self._write_file, relative, content)

    async def edit_file(self, relative: str, old: str, new: str) -> str:
        return await asyncio.to_thread(self._edit_file, relative, old, new)

    async def preview_write(self, relative: str, content: str) -> str | None:
        return await asyncio.to_thread(self._preview_write, relative, content)

    async def preview_edit(self, relative: str, old: str, new: str) -> str:
        return await asyncio.to_thread(self._preview_edit, relative, old, new)

    async def run_command(self, command: str) -> CommandResult:
        tree = ProcessTree()
        try:
            return await asyncio.to_thread(self._run_command, command, tree)
        except asyncio.CancelledError:
            # The worker thread can't be cancelled; stopping the command ends it.
            tree.kill()
            raise

    def truncate(self, text: str) -> str:
        if len(text) <= self._max_output_chars:
            return text
        omitted = len(text) - self._max_output_chars
        return text[: self._max_output_chars] + f"\n… [{omitted} characters truncated]"

    # -- blocking implementations (run in a worker thread) ------------------

    def _list_directory(self, relative: str) -> str:
        directory = self.resolve(relative)
        if not directory.is_dir():
            raise WorkspaceError(f"'{relative}' is not a directory.")
        entries = sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        lines = [
            f"{entry.name}/" if entry.is_dir() else f"{entry.name}  ({entry.stat().st_size} bytes)"
            for entry in entries[:MAX_LIST_ENTRIES]
        ]
        if len(entries) > MAX_LIST_ENTRIES:
            lines.append(f"… {len(entries) - MAX_LIST_ENTRIES} more entries")
        return "\n".join(lines) or "(empty directory)"

    def _load_text(self, relative: str) -> tuple[Path, str]:
        """Read a text file exactly as stored (line endings preserved)."""
        path = self.resolve(relative)
        if not path.is_file():
            raise WorkspaceError(f"File '{relative}' does not exist.")
        if path.stat().st_size > MAX_READ_BYTES:
            raise WorkspaceError(f"File '{relative}' is larger than {MAX_READ_BYTES} bytes.")
        data = path.read_bytes()
        if b"\x00" in data[:BINARY_SNIFF_BYTES]:
            raise WorkspaceError(f"File '{relative}' looks binary and cannot be read as text.")
        return path, data.decode("utf-8", errors="replace")

    def _read_file(self, relative: str) -> str:
        return self.truncate(self._load_text(relative)[1])

    def _edit_file(self, relative: str, old: str, new: str) -> str:
        path, before = self._load_text(relative)
        path.write_text(apply_edit(before, old, new), encoding="utf-8", newline="")
        return f"Edited {self.display(path)}."

    def _preview_edit(self, relative: str, old: str, new: str) -> str:
        path, before = self._load_text(relative)
        return unified_diff(self.display(path), before, apply_edit(before, old, new))

    def _preview_write(self, relative: str, content: str) -> str | None:
        """Diff against the existing file, or None when the file is new."""
        path = self.resolve(relative)
        if not path.is_file():
            return None
        _, before = self._load_text(relative)
        return unified_diff(self.display(path), before, content)

    def _write_file(self, relative: str, content: str) -> str:
        path = self.resolve(relative)
        if path == self.root or path.is_dir():
            raise WorkspaceError(f"'{relative}' is a directory.")
        path.parent.mkdir(parents=True, exist_ok=True)
        existed = path.exists()
        # newline="" writes the content as given (no CRLF translation on Windows).
        path.write_text(content, encoding="utf-8", newline="")
        verb = "Updated" if existed else "Created"
        return f"{verb} {self.display(path)} ({len(content.encode('utf-8'))} bytes)."

    def _run_command(self, command: str, tree: ProcessTree) -> CommandResult:
        try:
            code, stdout, stderr = tree.run(shell_argv(command), self.root, self._command_timeout_s)
        except OSError as exc:
            raise WorkspaceError(f"Could not start the command: {exc.strerror}") from exc
        if code is None:
            return CommandResult(None, self.truncate(_decode(stdout) + _decode(stderr)), True)
        output = _decode(stdout)
        if stderr:
            output += ("\n" if output else "") + "[stderr]\n" + _decode(stderr)
        return CommandResult(code, self.truncate(output), timed_out=False)


def shell_name() -> str:
    return "Windows PowerShell" if sys.platform == "win32" else "POSIX sh"


def shell_argv(command: str) -> list[str]:
    if sys.platform == "win32":
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command]
    return ["/bin/sh", "-c", command]


def _decode(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")
