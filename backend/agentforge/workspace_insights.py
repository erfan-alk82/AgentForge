"""Read-only views of a workspace for the UI: statistics, git state, files.

Everything here reads; nothing changes the workspace. Paths from the browser
are relative to the workspace and can never leave it. Git is optional: without
it, or outside a repository, `git` is None.
"""

from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from agentforge.agent.scan import FoundFiles, Scanner, WorkspaceStats
from agentforge.errors import AppError

MAX_LIST_ENTRIES = 1000
MAX_PREVIEW_BYTES = 256_000
BINARY_SNIFF_BYTES = 8192
FIND_MAX_RESULTS = 50
GIT_TIMEOUT_S = 5.0
# https://user:secret@host/... -> https://host/...
URL_CREDENTIALS = re.compile(r"(?<=://)[^/@\s]+@")


@dataclass(frozen=True)
class GitInfo:
    branch: str | None
    changed_files: int
    last_commit: dict[str, str] | None
    remote: str | None
    # Repository root when the workspace is a subfolder of a larger repository.
    repository_root: str | None = None


@dataclass(frozen=True)
class FileEntry:
    name: str
    path: str
    kind: str
    size: int | None
    modified: str | None


@dataclass(frozen=True)
class FilePreview:
    path: str
    size: int
    text: str | None
    truncated: bool
    binary: bool


def inside(root: Path, relative: str) -> Path:
    """Resolve `relative` under `root`; refuse anything that escapes it."""
    candidate = (root / (relative or ".")).resolve()
    if candidate != root and not candidate.is_relative_to(root):
        raise AppError("outside_workspace", "That path is outside the workspace.", status_code=403)
    return candidate


class WorkspaceInsights:
    def __init__(self, scanner: Scanner) -> None:
        self._scanner = scanner

    @property
    def engine(self) -> str:
        return self._scanner.name

    async def stats(self, root: Path) -> WorkspaceStats:
        return await asyncio.to_thread(self._scanner.stats, root)

    async def find(self, root: Path, pattern: str) -> FoundFiles:
        return await asyncio.to_thread(
            lambda: self._scanner.find(root, pattern, max_results=FIND_MAX_RESULTS)
        )

    async def git(self, root: Path) -> GitInfo | None:
        return await asyncio.to_thread(_git_info, root)

    async def list_files(self, root: Path, relative: str) -> tuple[list[FileEntry], bool]:
        return await asyncio.to_thread(_list_files, root, relative)

    async def preview(self, root: Path, relative: str) -> FilePreview:
        return await asyncio.to_thread(_preview, root, relative)


def _git(root: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            # Looking at a folder must not execute what its .git/config asks for.
            ["git", "-c", "core.fsmonitor=false", "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _git_info(root: Path) -> GitInfo | None:
    if shutil.which("git") is None or _git(root, "rev-parse", "--is-inside-work-tree") != "true":
        return None
    status = _git(root, "status", "--porcelain") or ""
    log = _git(root, "log", "-1", "--format=%h%x09%s%x09%cI")
    last = None
    if log and log.count("\t") >= 2:
        sha, subject, when = log.split("\t", 2)
        last = {"sha": sha, "subject": subject, "date": when}
    remote = _git(root, "remote", "get-url", "origin")
    top = _git(root, "rev-parse", "--show-toplevel")
    is_subfolder = top is not None and Path(top).resolve() != root.resolve()
    return GitInfo(
        branch=_git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        changed_files=len([line for line in status.splitlines() if line.strip()]),
        last_commit=last,
        remote=URL_CREDENTIALS.sub("", remote) if remote else None,
        repository_root=str(Path(top).resolve()) if is_subfolder and top else None,
    )


def _list_files(root: Path, relative: str) -> tuple[list[FileEntry], bool]:
    directory = inside(root, relative)
    if not directory.is_dir():
        raise AppError("not_a_folder", "That folder does not exist.", status_code=404)
    try:
        children = list(directory.iterdir())
    except OSError as exc:
        raise AppError("list_failed", f"Cannot list this folder: {exc.strerror}") from exc
    entries: list[FileEntry] = []
    for child in children:
        try:
            if child.is_symlink():
                continue
            is_dir = child.is_dir()
            info = child.stat()
        except OSError:
            continue
        entries.append(
            FileEntry(
                name=child.name,
                path=child.relative_to(root).as_posix(),
                kind="dir" if is_dir else "file",
                size=None if is_dir else info.st_size,
                modified=datetime.fromtimestamp(info.st_mtime, UTC).isoformat(),
            )
        )
    entries.sort(key=lambda e: (e.kind != "dir", e.name.lower()))
    return entries[:MAX_LIST_ENTRIES], len(entries) > MAX_LIST_ENTRIES


def _preview(root: Path, relative: str) -> FilePreview:
    path = inside(root, relative)
    if not path.is_file():
        raise AppError("not_a_file", "That file does not exist.", status_code=404)
    size = path.stat().st_size
    with path.open("rb") as handle:
        data = handle.read(MAX_PREVIEW_BYTES)
    rel = path.relative_to(root).as_posix()
    if b"\x00" in data[:BINARY_SNIFF_BYTES]:
        return FilePreview(rel, size, None, False, True)
    text = data.decode("utf-8", errors="replace")
    return FilePreview(rel, size, text, size > MAX_PREVIEW_BYTES, False)
