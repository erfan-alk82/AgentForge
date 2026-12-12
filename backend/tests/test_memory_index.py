"""Memory index: ranking rules, and parity between the Python and Rust engines."""

from __future__ import annotations

import random

import pytest

from agentforge.memory.index import (
    SECONDS_PER_DAY,
    Hit,
    IndexEntry,
    MemoryIndex,
    PythonMemoryIndex,
    load_index_engine,
)
from agentforge.memory.text import item_terms, normalize_path, paths_in, tokens

NOW = 1_800_000_000.0

try:
    RUST: type[MemoryIndex] | None = load_index_engine("rust")
except ImportError:
    RUST = None

ENGINES = [PythonMemoryIndex] + ([RUST] if RUST else [])


def entry(
    item_id: str,
    title: str,
    body: str = "",
    paths: tuple[str, ...] = (),
    *,
    kind: str = "fact",
    confidence: float = 1.0,
    age_days: float = 0.0,
    recallable: bool = True,
) -> IndexEntry:
    return IndexEntry(
        id=item_id,
        terms=tuple(item_terms(title, body, list(paths))),
        paths=paths,
        kind=kind,
        confidence=confidence,
        updated=NOW - age_days * SECONDS_PER_DAY,
        recallable=recallable,
    )


def build(engine: type[MemoryIndex], *entries: IndexEntry) -> MemoryIndex:
    index = engine()
    for e in entries:
        index.upsert(e)
    return index


def ids(hits: list[Hit]) -> list[str]:
    return [hit.id for hit in hits]


def test_tokens_and_paths() -> None:
    expected = ["refresh", "token", "stored", "redi"]
    assert tokens("The Refresh tokens are stored in Redis!") == expected
    assert normalize_path("./src\\api/auth.py") == "src/api/auth.py"
    assert normalize_path("src/api/") == "src/api/"
    for bad in ("/etc/passwd", "C:/x", "../x", "a/../../b"):
        with pytest.raises(Exception, match="workspace"):
            normalize_path(bad)
    assert paths_in("Fix src/api/auth.py and README.md, not ../secret.txt") == [
        "src/api/auth.py",
        "README.md",
    ]


@pytest.mark.parametrize("engine", ENGINES)
def test_text_relevance_prefers_rarer_and_title_terms(engine: type[MemoryIndex]) -> None:
    index = build(
        engine,
        entry("a", "Use Redis for sessions"),
        entry("b", "Session cookies", "we store session ids in redis too"),
        entry("c", "Logging setup", "structured logs"),
    )
    hits = index.query(tokens("redis sessions"), [], now=NOW, limit=10)
    assert ids(hits) == ["a", "b"]
    assert hits[0].terms == ("redi", "session")


@pytest.mark.parametrize("engine", ENGINES)
def test_paths_match_files_folders_and_neighbours(engine: type[MemoryIndex]) -> None:
    index = build(
        engine,
        entry("exact", "Auth notes", paths=("src/api/auth.py",)),
        entry("folder", "API rules", paths=("src/api/",)),
        entry("sibling", "Users module", paths=("src/api/users.py",)),
        entry("other", "Docs", paths=("docs/readme.md",)),
    )
    hits = index.query([], ["src/api/auth.py"], now=NOW, limit=10)
    assert ids(hits) == ["exact", "folder", "sibling"]
    assert [h.path for h in hits] == ["src/api/auth.py", "src/api/", "src/api/users.py"]
    folder_query = index.query([], ["src/"], now=NOW, limit=10)
    assert set(ids(folder_query)) == {"exact", "folder", "sibling"}


@pytest.mark.parametrize("engine", ENGINES)
def test_links_spread_relevance_with_decay(engine: type[MemoryIndex]) -> None:
    index = build(
        engine,
        entry("decision", "Use JWT for auth"),
        entry("reason", "Mobile clients can't keep cookies"),
        entry("far", "App store review notes"),
    )
    index.link("decision", "reason", "decided_by")
    index.link("reason", "far", "relates_to")
    hits = index.query(tokens("jwt"), [], now=NOW, limit=10)
    assert ids(hits) == ["decision", "reason", "far"]
    assert (hits[1].via, hits[1].via_kind, hits[1].hops) == ("decision", "decided_by", 1)
    assert hits[2].hops == 2 and hits[2].score == pytest.approx(hits[0].score / 4)
    assert ids(index.query(tokens("jwt"), [], now=NOW, limit=10, hops=1)) == ["decision", "reason"]
    index.unlink("decision", "reason", "decided_by")
    assert ids(index.query(tokens("jwt"), [], now=NOW, limit=10)) == ["decision"]


@pytest.mark.parametrize("engine", ENGINES)
def test_confidence_recency_status_and_kinds(engine: type[MemoryIndex]) -> None:
    index = build(
        engine,
        entry("sure", "Deploy with docker", confidence=1.0),
        entry("unsure", "Deploy with docker", confidence=0.2),
        entry("old", "Deploy with docker", age_days=360),
        entry("gone", "Deploy with docker", recallable=False),
        entry("rule", "Deploy with docker", kind="decision"),
    )
    hits = index.query(tokens("deploy docker"), [], now=NOW, limit=10)
    assert "gone" not in ids(hits)
    scores = {h.id: h.score for h in hits}
    assert scores["sure"] == pytest.approx(scores["rule"])
    assert scores["unsure"] == pytest.approx(scores["sure"] * 0.6)
    assert scores["old"] == pytest.approx(scores["sure"] * (0.25 + 0.75 * 0.5**4))
    assert ids(hits) == ["rule", "sure", "unsure", "old"]  # equal scores fall back to id order
    assert ids(index.query(tokens("deploy"), [], now=NOW, limit=10, kinds=["decision"])) == ["rule"]


@pytest.mark.parametrize("engine", ENGINES)
def test_updates_and_removal(engine: type[MemoryIndex]) -> None:
    index = build(engine, entry("a", "Cache with redis"), entry("b", "Queue with redis"))
    index.link("a", "b", "relates_to")
    index.upsert(entry("a", "Cache with memcached"))
    assert ids(index.query(tokens("memcached"), [], now=NOW, limit=10)) == ["a", "b"]
    index.remove("a")
    assert len(index) == 1
    assert ids(index.query(tokens("memcached redis"), [], now=NOW, limit=10)) == ["b"]
    assert index.query([], [], now=NOW, limit=10) == []


# -- parity ------------------------------------------------------------------

WORDS = (
    "auth token redis cache api session deploy docker test flaky retry timeout user "
    "login schema migration index query budget quota model agent review"
).split()
FOLDERS = ["src/", "src/api/", "src/db/", "docs/", "tests/", ""]
EDGE_KINDS = ["depends_on", "contradicts", "relates_to", "decided_by", "supersedes"]


def random_corpus(seed: int, count: int) -> tuple[list[IndexEntry], list[tuple[str, str, str]]]:
    rng = random.Random(seed)
    entries = []
    for n in range(count):
        folder = rng.choice(FOLDERS)
        paths = tuple(
            rng.choice([f"{folder}f{rng.randrange(8)}.py", folder or "src/"])
            for _ in range(rng.randrange(3))
        )
        entries.append(
            entry(
                f"i{n:04d}",
                " ".join(rng.choices(WORDS, k=rng.randrange(1, 5))),
                " ".join(rng.choices(WORDS, k=rng.randrange(0, 12))),
                tuple(dict.fromkeys(paths)),
                kind=rng.choice(["decision", "fact", "mistake"]),
                confidence=round(rng.random(), 3),
                age_days=rng.randrange(0, 400),
                recallable=rng.random() > 0.15,
            )
        )
    edges = [
        (f"i{rng.randrange(count):04d}", f"i{rng.randrange(count):04d}", rng.choice(EDGE_KINDS))
        for _ in range(count)
    ]
    return entries, edges


def assert_same(expected: list[Hit], actual: list[Hit]) -> None:
    assert [h.id for h in actual] == [h.id for h in expected]
    for want, got in zip(expected, actual, strict=True):
        assert got.score == pytest.approx(want.score, rel=1e-9, abs=1e-12)
        assert (got.terms, got.path, got.via, got.via_kind, got.hops) == (
            want.terms,
            want.path,
            want.via,
            want.via_kind,
            want.hops,
        )


@pytest.mark.skipif(RUST is None, reason="Rust extension (agentforge_core) not installed")
@pytest.mark.parametrize("seed", range(12))
def test_rust_engine_matches_python(seed: int) -> None:
    assert RUST is not None
    entries, edges = random_corpus(seed, 300)
    python, rust = PythonMemoryIndex(), RUST()
    for index in (python, rust):
        for e in entries:
            index.upsert(e)
        for src, dst, kind in edges:
            index.link(src, dst, kind)
        for e in entries[::7]:
            index.remove(e.id)  # removal must drop postings, paths and links alike
    rng = random.Random(seed)
    for _ in range(25):
        terms = tokens(" ".join(rng.choices(WORDS, k=rng.randrange(0, 4))))
        paths = [rng.choice(["src/api/f1.py", "src/", "docs/f2.py", "tests/f0.py"])][
            : rng.randrange(2)
        ]
        kinds = rng.choice([None, ["decision"], ["fact", "mistake"]])
        hops = rng.randrange(3)
        args = {"now": NOW, "limit": 15, "hops": hops, "kinds": kinds}
        assert_same(python.query(terms, paths, **args), rust.query(terms, paths, **args))
    assert len(python) == len(rust)
