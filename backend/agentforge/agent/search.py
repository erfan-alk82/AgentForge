"""Workspace text search.

The pure-Python engine below is the reference implementation and the
fallback. When the optional Rust extension `agentforge_core` is installed it
is used instead; both must return identical results (see test_search_parity).

Semantics shared by both engines:
- Directories are walked in name order; entries in SKIP_DIRS are skipped, as
  are symlinks, files larger than max_file_bytes and files with a NUL byte in
  the first BINARY_SNIFF_BYTES.
- Files are decoded as UTF-8 with replacement and split on "\\n"; a trailing
  "\\r" is removed from each line.
- `glob` matches the file name only and supports `*` and `?`.
- Results stop after max_matches; `truncated` reports that more may exist.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from agentforge.agent.errors import WorkspaceError

SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        "target",
    }
)
BINARY_SNIFF_BYTES = 8192
MAX_LINE_CHARS = 300
MAX_PATTERN_CHARS = 500

EngineName = Literal["python", "rust"]


@dataclass(frozen=True)
class SearchMatch:
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class SearchResult:
    matches: tuple[SearchMatch, ...]
    truncated: bool
    engine: EngineName


@dataclass(frozen=True)
class SearchQuery:
    pattern: str
    is_regex: bool = False
    case_sensitive: bool = True
    glob: str | None = None
    max_matches: int = 200
    max_file_bytes: int = 1_000_000


class SearchEngine(Protocol):
    name: EngineName

    def search(self, root: Path, query: SearchQuery) -> SearchResult: ...


def glob_to_regex(glob: str) -> str:
    """Translate a `*`/`?` wildcard to an anchored regex (same rule as the Rust engine)."""
    parts = [".*" if c == "*" else "." if c == "?" else re.escape(c) for c in glob]
    return "^" + "".join(parts) + "$"


def validate_query(query: SearchQuery) -> None:
    if not query.pattern:
        raise WorkspaceError("Search pattern must not be empty.")
    if len(query.pattern) > MAX_PATTERN_CHARS:
        raise WorkspaceError(f"Search pattern exceeds {MAX_PATTERN_CHARS} characters.")


class PythonSearchEngine:
    name: EngineName = "python"

    def search(self, root: Path, query: SearchQuery) -> SearchResult:
        validate_query(query)
        matcher = _compile(query)
        name_filter = re.compile(glob_to_regex(query.glob)) if query.glob else None
        matches: list[SearchMatch] = []
        for path in _walk(root):
            if name_filter and not name_filter.match(path.name):
                continue
            text = _read_text(path, query.max_file_bytes)
            if text is None:
                continue
            # Cheap whole-file check first: most files do not match at all. Only valid
            # for literals; a regex such as "^x" means something else on the whole file.
            if not query.is_regex and not matcher.search(text):
                continue
            relative = path.relative_to(root).as_posix()
            for number, line in enumerate(text.split("\n"), start=1):
                line = line.removesuffix("\r")
                if matcher.search(line):
                    matches.append(SearchMatch(relative, number, line[:MAX_LINE_CHARS]))
                    if len(matches) > query.max_matches:
                        return SearchResult(tuple(matches[:-1]), True, self.name)
        return SearchResult(tuple(matches), False, self.name)


def _compile(query: SearchQuery) -> re.Pattern[str]:
    source = query.pattern if query.is_regex else re.escape(query.pattern)
    flags = 0 if query.case_sensitive else re.IGNORECASE
    try:
        return re.compile(source, flags)
    except re.error as exc:
        raise WorkspaceError(f"Invalid regular expression: {exc}") from exc


def _walk(root: Path):  # type: ignore[no-untyped-def]
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        base = Path(directory)
        for name in sorted(files):
            path = base / name
            if not path.is_symlink():
                yield path


def _read_text(path: Path, max_bytes: int) -> str | None:
    try:
        if path.stat().st_size > max_bytes:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:BINARY_SNIFF_BYTES]:
        return None
    return data.decode("utf-8", errors="replace")


def load_engine(preference: str = "auto") -> SearchEngine:
    """Pick the search engine: 'auto' uses Rust when installed, else Python."""
    if preference not in {"auto", "python", "rust"}:
        raise ValueError(f"Unknown search engine '{preference}'.")
    if preference == "python":
        return PythonSearchEngine()
    try:
        from agentforge.agent.rust_search import RustSearchEngine
    except ImportError:
        if preference == "rust":
            raise
        return PythonSearchEngine()
    return RustSearchEngine()
