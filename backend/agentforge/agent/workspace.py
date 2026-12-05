"""Workspace-scoped file and command operations used by agent tools.

Every path is resolved and checked against the workspace root, so `..`,
absolute paths and symlinks cannot reach outside it. Commands run in the
workspace directory under the user's account: this is NOT a sandbox, which
is why the tool layer requires human approval before each command.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

MAX_LIST_ENTRIES = 200
MAX_READ_BYTES = 512_000
BINARY_SNIFF_BYTES = 8192


class WorkspaceError(Exception):
    """A tool-level failure reported back to the model, not a server error."""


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
    def __init__(self, root: Path, *, max_output_chars: int, command_timeout_s: float) -> None:
        self.root = root.resolve()
        self._max_output_chars = max_output_chars
        self._command_timeout_s = command_timeout_s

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

    async def run_command(self, command: str) -> CommandResult:
        return await asyncio.to_thread(self._run_command, command)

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

    def _read_file(self, relative: str) -> str:
        path = self.resolve(relative)
        if not path.is_file():
            raise WorkspaceError(f"File '{relative}' does not exist.")
        if path.stat().st_size > MAX_READ_BYTES:
            raise WorkspaceError(f"File '{relative}' is larger than {MAX_READ_BYTES} bytes.")
        data = path.read_bytes()
        if b"\x00" in data[:BINARY_SNIFF_BYTES]:
            raise WorkspaceError(f"File '{relative}' looks binary and cannot be read as text.")
        return self.truncate(data.decode("utf-8", errors="replace"))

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

    def _run_command(self, command: str) -> CommandResult:
        try:
            completed = subprocess.run(
                shell_argv(command),
                cwd=self.root,
                capture_output=True,
                timeout=self._command_timeout_s,
                stdin=subprocess.DEVNULL,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            output = _decode(exc.stdout) + _decode(exc.stderr)
            return CommandResult(None, self.truncate(output), timed_out=True)
        except OSError as exc:
            raise WorkspaceError(f"Could not start the command: {exc.strerror}") from exc
        output = _decode(completed.stdout)
        if completed.stderr:
            output += ("\n" if output else "") + "[stderr]\n" + _decode(completed.stderr)
        return CommandResult(completed.returncode, self.truncate(output), timed_out=False)


def shell_name() -> str:
    return "Windows PowerShell" if sys.platform == "win32" else "POSIX sh"


def shell_argv(command: str) -> list[str]:
    if sys.platform == "win32":
        return ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command]
    return ["/bin/sh", "-c", command]


def _decode(data: bytes | str | None) -> str:
    if data is None:
        return ""
    if isinstance(data, str):
        return data
    return data.decode("utf-8", errors="replace")
