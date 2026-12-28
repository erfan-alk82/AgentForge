"""Adapter for the optional Rust search engine (`agentforge_core`).

Importing this module raises ImportError when the extension is not
installed; `search.load_engine` then falls back to the Python engine.
"""

from __future__ import annotations

from pathlib import Path

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.search import (
    EngineName,
    SearchMatch,
    SearchQuery,
    SearchResult,
    validate_query,
)
from agentforge.native import load_core

agentforge_core = load_core()


class RustSearchEngine:
    name: EngineName = "rust"
    version: str = agentforge_core.__version__

    def search(self, root: Path, query: SearchQuery) -> SearchResult:
        validate_query(query)
        try:
            raw_matches, truncated = agentforge_core.search(
                str(root),
                query.pattern,
                is_regex=query.is_regex,
                case_sensitive=query.case_sensitive,
                glob=query.glob,
                max_matches=query.max_matches,
                max_file_bytes=query.max_file_bytes,
            )
        except ValueError as exc:
            raise WorkspaceError(f"Invalid regular expression: {exc}") from exc
        matches = tuple(SearchMatch(path, line, text) for path, line, text in raw_matches)
        return SearchResult(matches, bool(truncated), self.name)
