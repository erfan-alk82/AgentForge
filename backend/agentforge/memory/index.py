"""Ranking memory items for an agent: the `MemoryIndex` interface and its Python reference.

The index holds one workspace's items in memory (terms, paths, links) and
answers "which items matter for this text and these files?". The optional Rust
engine (`agentforge_core.MemoryIndex`) implements the same algorithm; the
parity tests in tests/test_memory_index.py hold both to identical results.

Scoring, step by step (both engines must follow it exactly):

1. Text: BM25 (k1=1.2, b=0.75) over the item's terms, summed over the
   distinct query terms in sorted order; `text = s / (s + 1)`.
2. Paths: per query path and item path, the best of
   exact match 1.0 · item folder contains the query path 0.8 ·
   query folder contains the item 0.6 · same folder 0.3.
   Ties pick the lexicographically smallest item path.
3. `direct = text + path` for recallable items.
4. Links: the SEED_LIMIT best direct items (by score, then id) spread
   relevance over links in both directions for up to `hops` steps, halving
   at each step. Nodes are visited in id order, neighbours in (id, kind)
   order, and a node only takes a strictly greater value.
5. `score = relevance x (0.5 + 0.5 x confidence) x recency`, where
   `recency = 0.25 + 0.75 x 0.5^(age_days / 90)`.
6. Results: recallable items of the requested kinds with score > 0, by
   score (high first), then id.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal, Protocol

EngineName = Literal["python", "rust"]

K1 = 1.2
B = 0.75
HOP_DECAY = 0.5
SEED_LIMIT = 200
HALF_LIFE_DAYS = 90.0
RECENCY_FLOOR = 0.25
SECONDS_PER_DAY = 86_400.0
PATH_EXACT = 1.0
PATH_IN_FOLDER = 0.8
PATH_FOLDER_QUERY = 0.6
PATH_SAME_FOLDER = 0.3


@dataclass(frozen=True)
class IndexEntry:
    id: str
    terms: tuple[str, ...]
    paths: tuple[str, ...]
    kind: str
    confidence: float
    updated: float  # unix seconds
    recallable: bool


@dataclass(frozen=True)
class Hit:
    id: str
    score: float
    terms: tuple[str, ...]  # query terms the item contains, sorted
    path: str | None  # the item path that matched a query path
    via: str | None  # the item it was reached from over a link
    via_kind: str | None
    hops: int


class MemoryIndex(Protocol):
    name: EngineName

    def upsert(self, entry: IndexEntry) -> None: ...
    def remove(self, item_id: str) -> None: ...
    def link(self, src: str, dst: str, kind: str) -> None: ...
    def unlink(self, src: str, dst: str, kind: str) -> None: ...
    def query(
        self,
        terms: list[str],
        paths: list[str],
        *,
        now: float,
        limit: int,
        hops: int = 2,
        kinds: list[str] | None = None,
    ) -> list[Hit]: ...
    def __len__(self) -> int: ...


def parent(path: str) -> str:
    """The folder of a file path with a trailing '/', or '' at the top level."""
    head, sep, _ = path.rstrip("/").rpartition("/")
    return f"{head}/" if sep else ""


def path_score(query: str, item: str) -> float:
    if query == item:
        return PATH_EXACT
    if item.endswith("/") and query.startswith(item):
        return PATH_IN_FOLDER
    if query.endswith("/") and item.startswith(query):
        return PATH_FOLDER_QUERY
    if not query.endswith("/") and not item.endswith("/"):
        folder = parent(query)
        if folder and folder == parent(item):
            return PATH_SAME_FOLDER
    return 0.0


def recency(updated: float, now: float) -> float:
    age_days = max(0.0, now - updated) / SECONDS_PER_DAY
    return RECENCY_FLOOR + (1.0 - RECENCY_FLOOR) * math.pow(0.5, age_days / HALF_LIFE_DAYS)


class PythonMemoryIndex:
    """Reference engine: inverted index for terms, path maps, and an adjacency list."""

    name: EngineName = "python"

    def __init__(self) -> None:
        self._entries: dict[str, IndexEntry] = {}
        self._postings: dict[str, dict[str, int]] = defaultdict(dict)
        self._total_len = 0
        self._by_path: dict[str, set[str]] = defaultdict(set)
        # Folder -> item paths directly in it, for "same folder" matches.
        self._by_parent: dict[str, set[str]] = defaultdict(set)
        self._adjacency: dict[str, set[tuple[str, str]]] = defaultdict(set)

    def __len__(self) -> int:
        return len(self._entries)

    # -- changes ---------------------------------------------------------

    def upsert(self, entry: IndexEntry) -> None:
        self.remove(entry.id, keep_links=True)
        self._entries[entry.id] = entry
        self._total_len += len(entry.terms)
        counts: dict[str, int] = defaultdict(int)
        for term in entry.terms:
            counts[term] += 1
        for term, count in counts.items():
            self._postings[term][entry.id] = count
        for path in entry.paths:
            self._by_path[path].add(entry.id)
            self._by_parent[parent(path)].add(path)

    def remove(self, item_id: str, *, keep_links: bool = False) -> None:
        entry = self._entries.pop(item_id, None)
        if entry is not None:
            self._total_len -= len(entry.terms)
            for term in set(entry.terms):
                postings = self._postings[term]
                postings.pop(item_id, None)
                if not postings:
                    del self._postings[term]
            for path in entry.paths:
                ids = self._by_path[path]
                ids.discard(item_id)
                if not ids:
                    del self._by_path[path]
                    siblings = self._by_parent[parent(path)]
                    siblings.discard(path)
                    if not siblings:
                        del self._by_parent[parent(path)]
        if not keep_links:
            for other, kind in self._adjacency.pop(item_id, set()):
                self._adjacency[other].discard((item_id, kind))

    def link(self, src: str, dst: str, kind: str) -> None:
        if src != dst:
            self._adjacency[src].add((dst, kind))
            self._adjacency[dst].add((src, kind))

    def unlink(self, src: str, dst: str, kind: str) -> None:
        self._adjacency[src].discard((dst, kind))
        self._adjacency[dst].discard((src, kind))

    # -- queries ---------------------------------------------------------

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
        direct, matched, by_path = self._direct(sorted(set(terms)), paths)
        relevance = dict(direct)
        via: dict[str, tuple[str, str, int]] = {}
        seeds = sorted(direct, key=lambda i: (-direct[i], i))[:SEED_LIMIT]
        frontier = sorted(seeds)
        for hop in range(1, hops + 1):
            reached: set[str] = set()
            for node in frontier:
                carried = relevance[node] * HOP_DECAY
                for other, kind in sorted(self._adjacency.get(node, ())):
                    entry = self._entries.get(other)
                    if entry is None or not entry.recallable:
                        continue
                    if carried > relevance.get(other, 0.0):
                        relevance[other] = carried
                        via[other] = (node, kind, hop)
                        reached.add(other)
            frontier = sorted(reached)
        wanted = set(kinds) if kinds else None
        hits = []
        for item_id, value in relevance.items():
            entry = self._entries[item_id]
            if wanted is not None and entry.kind not in wanted:
                continue
            score = value * (0.5 + 0.5 * entry.confidence) * recency(entry.updated, now)
            if score <= 0.0:
                continue
            link = via.get(item_id)
            hits.append(
                Hit(
                    id=item_id,
                    score=score,
                    terms=tuple(matched.get(item_id, ())),
                    path=by_path.get(item_id),
                    via=link[0] if link else None,
                    via_kind=link[1] if link else None,
                    hops=link[2] if link else 0,
                )
            )
        hits.sort(key=lambda h: (-h.score, h.id))
        return hits[:limit]

    def _direct(
        self, terms: list[str], paths: list[str]
    ) -> tuple[dict[str, float], dict[str, list[str]], dict[str, str]]:
        count = len(self._entries)
        text: dict[str, float] = defaultdict(float)
        matched: dict[str, list[str]] = defaultdict(list)
        if count and terms:
            average = self._total_len / count
            for term in terms:
                postings = self._postings.get(term)
                if not postings:
                    continue
                df = len(postings)
                idf = math.log(1.0 + (count - df + 0.5) / (df + 0.5))
                for item_id, tf in postings.items():
                    length = len(self._entries[item_id].terms)
                    norm = tf + K1 * (1.0 - B + B * length / average)
                    text[item_id] += idf * tf * (K1 + 1.0) / norm
                    matched[item_id].append(term)
        best_path: dict[str, tuple[float, str]] = {}
        for item_path in self._path_candidates(paths):
            score = max(path_score(q, item_path) for q in paths)
            if score <= 0.0:
                continue
            for item_id in self._by_path[item_path]:
                current = best_path.get(item_id)
                if (
                    current is None
                    or score > current[0]
                    or (score == current[0] and item_path < current[1])
                ):
                    best_path[item_id] = (score, item_path)
        direct: dict[str, float] = {}
        for item_id in set(text) | set(best_path):
            if not self._entries[item_id].recallable:
                continue
            s = text.get(item_id, 0.0)
            value = (s / (s + 1.0) if s > 0.0 else 0.0) + best_path.get(item_id, (0.0, ""))[0]
            if value > 0.0:
                direct[item_id] = value
        by_path = {item_id: path for item_id, (_, path) in best_path.items()}
        return direct, matched, by_path

    def _path_candidates(self, paths: list[str]) -> set[str]:
        """Item paths that can score for these query paths (see path_score)."""
        found: set[str] = set()
        for query in paths:
            if query in self._by_path:
                found.add(query)
            folder = parent(query)
            while folder:  # folders that contain the query path
                if folder in self._by_path:
                    found.add(folder)
                folder = parent(folder)
            if query.endswith("/"):  # items inside a queried folder
                found.update(p for p in self._by_path if p.startswith(query))
            else:
                found.update(self._by_parent.get(parent(query), ()))
        return found


def load_index_engine(preference: str = "auto") -> type[MemoryIndex]:
    """The index class to use: 'auto' prefers Rust when the extension is installed."""
    if preference not in {"auto", "python", "rust"}:
        raise ValueError(f"Unknown memory engine '{preference}'.")
    if preference == "python":
        return PythonMemoryIndex
    try:
        from agentforge.memory.rust_index import RustMemoryIndex
    except ImportError:
        if preference == "rust":
            raise
        return PythonMemoryIndex
    return RustMemoryIndex
