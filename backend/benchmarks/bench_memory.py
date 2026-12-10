"""Benchmark memory index engines at 10k / 100k / 1M items.

Usage (from backend/):
    uv run python benchmarks/bench_memory.py [--sizes 10000,100000,1000000] [--repeat 5]

Builds a deterministic synthetic memory (Zipf-like vocabulary, file paths in
nested folders, about one link per item) in each engine, then reports the
build time and the median time of each query. Recall in a task is one query,
so the query times are what a user waits for.
"""

from __future__ import annotations

import argparse
import platform
import random
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentforge.memory.index import (  # noqa: E402
    IndexEntry,
    MemoryIndex,
    PythonMemoryIndex,
    load_index_engine,
)

NOW = 1_800_000_000.0
VOCABULARY = 5_000
KINDS = ["decision", "fact", "mistake", "file", "experience", "goal"]
LINK_KINDS = ["depends_on", "relates_to", "decided_by", "contradicts"]

QUERIES: dict[str, dict[str, object]] = {
    "rare terms": {"terms": ["w4100", "w4711"], "paths": []},
    "common terms": {"terms": ["w1", "w2", "w3"], "paths": []},
    "file": {"terms": [], "paths": ["pkg7/mod3/file11.py"]},
    "folder": {"terms": [], "paths": ["pkg7/"]},
    "task (terms + file)": {"terms": ["w5", "w250", "w3000"], "paths": ["pkg2/mod1/file4.py"]},
    "decisions for file": {
        "terms": [],
        "paths": ["pkg7/mod3/file11.py"],
        "hops": 0,
        "kinds": ["decision"],
    },
}


def corpus(size: int) -> tuple[list[IndexEntry], list[tuple[str, str, str]]]:
    rng = random.Random(size)
    # Zipf-like: low word numbers are common, high ones rare.
    weights = [1.0 / (n + 1) for n in range(VOCABULARY)]
    words = [f"w{n}" for n in range(VOCABULARY)]
    entries = []
    for n in range(size):
        terms = tuple(rng.choices(words, weights, k=rng.randrange(6, 40)))
        folder = f"pkg{rng.randrange(50)}/mod{rng.randrange(10)}/"
        paths: tuple[str, ...] = ()
        if rng.random() < 0.6:
            paths = (f"{folder}file{rng.randrange(30)}.py",)
        if rng.random() < 0.05:
            paths = (*paths, folder)
        entries.append(
            IndexEntry(
                id=f"{n:08x}",
                terms=terms,
                paths=paths,
                kind=rng.choice(KINDS),
                confidence=rng.random(),
                updated=NOW - rng.randrange(0, 400 * 86_400),
                recallable=rng.random() > 0.1,
            )
        )
    links = [
        (f"{rng.randrange(size):08x}", f"{rng.randrange(size):08x}", rng.choice(LINK_KINDS))
        for _ in range(size)
    ]
    return entries, links


def timed(fn: Callable[[], object], repeat: int) -> float:
    samples = []
    for _ in range(repeat):
        start = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - start)
    return statistics.median(samples)


def bench(engine: type[MemoryIndex], size: int, repeat: int) -> dict[str, float]:
    entries, links = corpus(size)
    start = time.perf_counter()
    index = engine()
    for entry in entries:
        index.upsert(entry)
    for src, dst, kind in links:
        index.link(src, dst, kind)
    results = {"build (s)": time.perf_counter() - start}
    for name, spec in QUERIES.items():

        def run(spec: dict[str, object] = spec) -> object:
            return index.query(
                spec["terms"],  # type: ignore[arg-type]
                spec["paths"],  # type: ignore[arg-type]
                now=NOW,
                limit=20,
                hops=spec.get("hops", 2),  # type: ignore[arg-type]
                kinds=spec.get("kinds"),  # type: ignore[arg-type]
            )

        results[f"{name} (ms)"] = timed(run, repeat) * 1000
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sizes", default="10000,100000,1000000")
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    engines: list[type[MemoryIndex]] = [PythonMemoryIndex]
    try:
        engines.append(load_index_engine("rust"))
    except ImportError:
        print("Rust extension not installed: benchmarking Python only.\n")
    print(f"{platform.platform()} · Python {platform.python_version()}")
    for size in (int(s) for s in args.sizes.split(",")):
        rows = {engine.name: bench(engine, size, args.repeat) for engine in engines}
        names = list(rows)
        both = len(names) == 2
        print(f"\n## {size:,} items\n")
        print("| measure | " + " | ".join(names) + (" | speed-up" if both else "") + " |")
        print("|" + "---|" * (len(names) + 1 + both))
        for measure in rows[names[0]]:
            values = [rows[n][measure] for n in names]
            cells = " | ".join(f"{v:,.2f}" for v in values)
            extra = f" | {values[0] / values[1]:.1f}x" if both and values[1] else ""
            print(f"| {measure} | {cells}{extra} |")


if __name__ == "__main__":
    main()
