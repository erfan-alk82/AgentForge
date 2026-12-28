"""Workspace scanning: size statistics and file lookup by name.

The pure-Python functions are the reference and the fallback; the optional
Rust extension (`agentforge_core.workspace_stats` / `find_files`) walks
directories in parallel and must return identical results (tests/test_scan.py).

Rules shared by both: entries in SKIP_DIRS and symlinks are skipped, hidden
files count, and the walk stops after `max_entries` entries (files plus
directories), reporting `truncated`. Results are sorted, so walk order never
shows.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from agentforge.agent.search import SKIP_DIRS, glob_to_regex
from agentforge.native import load_core

MAX_ENTRIES = 200_000
TOP_EXTENSIONS = 12

ScannerName = Literal["python", "rust"]


@dataclass(frozen=True)
class ExtensionStat:
    extension: str
    files: int
    bytes: int


@dataclass(frozen=True)
class WorkspaceStats:
    files: int
    dirs: int
    bytes: int
    extensions: tuple[ExtensionStat, ...]
    truncated: bool
    engine: ScannerName


@dataclass(frozen=True)
class FoundFiles:
    paths: tuple[str, ...]
    truncated: bool
    engine: ScannerName


class Scanner(Protocol):
    name: ScannerName

    def stats(self, root: Path, *, max_entries: int = ..., top: int = ...) -> WorkspaceStats: ...

    def find(
        self, root: Path, pattern: str, *, max_results: int, max_entries: int = ...
    ) -> FoundFiles: ...


def extension(name: str) -> str:
    """Lowercased text after the last dot; empty for dotfiles such as `.env`."""
    index = name.rfind(".")
    return "" if index <= 0 else name[index + 1 :].lower()


def matcher(pattern: str) -> Callable[[str, str], bool]:
    """Wildcards (`*`, `?`) match the file name; otherwise a path substring. Case-insensitive."""
    lowered = pattern.lower()
    if "*" in lowered or "?" in lowered:
        regex = re.compile(glob_to_regex(lowered))
        return lambda name, _relative: regex.match(name.lower()) is not None
    return lambda _name, relative: lowered in relative.lower()


class _Budget:
    def __init__(self, maximum: int) -> None:
        self.left = maximum
        self.exhausted = False

    def take(self) -> bool:
        if self.left <= 0:
            self.exhausted = True
            return False
        self.left -= 1
        return True


def _list(directory: Path) -> tuple[list[Path], list[tuple[str, int]]]:
    dirs: list[Path] = []
    files: list[tuple[str, int]] = []
    try:
        entries = list(os.scandir(directory))
    except OSError:
        return dirs, files
    for entry in entries:
        try:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name not in SKIP_DIRS:
                    dirs.append(Path(entry.path))
            elif entry.is_file(follow_symlinks=False):
                files.append((entry.name, entry.stat(follow_symlinks=False).st_size))
        except OSError:
            continue
    return dirs, files


class PythonScanner:
    name: ScannerName = "python"

    def stats(
        self, root: Path, *, max_entries: int = MAX_ENTRIES, top: int = TOP_EXTENSIONS
    ) -> WorkspaceStats:
        budget = _Budget(max_entries)
        totals = {"files": 0, "dirs": 0, "bytes": 0}
        by_ext: dict[str, list[int]] = {}
        pending = [root]
        while pending:
            dirs, files = _list(pending.pop())
            for name, size in files:
                if not budget.take():
                    break
                totals["files"] += 1
                totals["bytes"] += size
                slot = by_ext.setdefault(extension(name), [0, 0])
                slot[0] += 1
                slot[1] += size
            else:
                children = [d for d in dirs if budget.take()]
                totals["dirs"] += len(children)
                pending.extend(children)
        ranked = sorted(by_ext.items(), key=lambda item: (-item[1][1], item[0]))[:top]
        return WorkspaceStats(
            totals["files"],
            totals["dirs"],
            totals["bytes"],
            tuple(ExtensionStat(ext, files, size) for ext, (files, size) in ranked),
            budget.exhausted,
            self.name,
        )

    def find(
        self, root: Path, pattern: str, *, max_results: int, max_entries: int = MAX_ENTRIES
    ) -> FoundFiles:
        budget = _Budget(max_entries)
        matches = matcher(pattern)
        found: list[str] = []
        pending: list[tuple[Path, str]] = [(root, "")]
        while pending:
            directory, prefix = pending.pop()
            dirs, files = _list(directory)
            for name, _size in files:
                if not budget.take():
                    break
                if matches(name, prefix + name):
                    found.append(prefix + name)
            else:
                pending.extend((d, f"{prefix}{d.name}/") for d in dirs if budget.take())
        found.sort()
        truncated = len(found) > max_results or budget.exhausted
        return FoundFiles(tuple(found[:max_results]), truncated, self.name)


class RustScanner:
    name: ScannerName = "rust"

    def __init__(self, core: Any) -> None:
        self._core = core

    def stats(
        self, root: Path, *, max_entries: int = MAX_ENTRIES, top: int = TOP_EXTENSIONS
    ) -> WorkspaceStats:
        files, dirs, size, extensions, truncated = self._core.workspace_stats(
            str(root), max_entries=max_entries, top=top
        )
        ranked = tuple(ExtensionStat(ext, n, b) for ext, n, b in extensions)
        return WorkspaceStats(files, dirs, size, ranked, bool(truncated), self.name)

    def find(
        self, root: Path, pattern: str, *, max_results: int, max_entries: int = MAX_ENTRIES
    ) -> FoundFiles:
        paths, truncated = self._core.find_files(
            str(root), pattern, max_results=max_results, max_entries=max_entries
        )
        return FoundFiles(tuple(paths), bool(truncated), self.name)


def load_scanner(preference: str = "auto") -> Scanner:
    """'auto' uses Rust when the installed extension has the scan functions, else Python."""
    if preference not in {"auto", "python", "rust"}:
        raise ValueError(f"Unknown scan engine '{preference}'.")
    if preference == "python":
        return PythonScanner()
    try:
        agentforge_core = load_core()
    except ImportError:
        if preference == "rust":
            raise
        return PythonScanner()
    if not hasattr(agentforge_core, "workspace_stats"):
        # An older extension build (search only).
        if preference == "rust":
            raise ImportError("agentforge_core is too old; rebuild it for scanning.")
        return PythonScanner()
    return RustScanner(agentforge_core)
