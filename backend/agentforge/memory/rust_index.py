"""The Rust memory index (`agentforge_core.MemoryIndex`) behind the `MemoryIndex` interface.

Importing this module raises ImportError when the optional extension isn't
installed; `load_index_engine` then falls back to `PythonMemoryIndex`.
"""

from __future__ import annotations

from agentforge.memory.index import EngineName, Hit, IndexEntry
from agentforge.native import load_core

_NativeIndex = load_core().MemoryIndex


class RustMemoryIndex:
    name: EngineName = "rust"

    def __init__(self) -> None:
        self._native = _NativeIndex()

    def __len__(self) -> int:
        return len(self._native)

    def upsert(self, entry: IndexEntry) -> None:
        self._native.upsert(
            entry.id,
            list(entry.terms),
            list(entry.paths),
            entry.kind,
            entry.confidence,
            entry.updated,
            entry.recallable,
        )

    def remove(self, item_id: str) -> None:
        self._native.remove(item_id)

    def link(self, src: str, dst: str, kind: str) -> None:
        self._native.link(src, dst, kind)

    def unlink(self, src: str, dst: str, kind: str) -> None:
        self._native.unlink(src, dst, kind)

    def query(
        self,
        terms: list[str],
        paths: list[str],
        *,
        now: float,
        limit: int,
        hops: int = 2,
        kinds: list[str] | None = None,
    ) -> list[Hit]:
        rows = self._native.query(
            terms, paths, now=now, limit=limit, hops=hops, kinds=kinds or None
        )
        return [
            Hit(
                id=item_id,
                score=score,
                terms=tuple(matched),
                path=path,
                via=via,
                via_kind=via_kind,
                hops=hops_taken,
            )
            for item_id, score, matched, path, via, via_kind, hops_taken in rows
        ]
