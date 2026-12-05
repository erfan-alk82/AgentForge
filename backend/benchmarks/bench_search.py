"""Benchmark workspace search engines on a synthetic repository.

Usage (from backend/):
    uv run python benchmarks/bench_search.py [--files 3000] [--lines 300] [--repeat 5]

Generates a deterministic corpus in a temporary directory, then reports the
median wall time of each engine per query. Results depend on hardware, disk
cache and OS; the corpus is read once before timing so all runs are warm-cache.
"""

from __future__ import annotations

import argparse
import platform
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentforge.agent.search import (  # noqa: E402
    PythonSearchEngine,
    SearchEngine,
    SearchQuery,
    load_engine,
)
from agentforge.agent.tools import SEARCH_MAX_MATCHES  # noqa: E402

WORDS = (
    "def class return import self value result config agent provider token "
    "async await workspace error handler request response TODO fixme"
).split()

# High enough that no query stops early: every engine scans the whole corpus.
FULL_SCAN = 10_000_000
TOOL_CAP = SEARCH_MAX_MATCHES

QUERIES = {
    "literal (rare)": SearchQuery(pattern="needle_marker", max_matches=FULL_SCAN),
    "literal (common)": SearchQuery(pattern="return", max_matches=FULL_SCAN),
    "ignore-case": SearchQuery(pattern="todo", case_sensitive=False, max_matches=FULL_SCAN),
    "regex": SearchQuery(pattern=r"def \w+_\d+\(", is_regex=True, max_matches=FULL_SCAN),
    "regex + glob": SearchQuery(
        pattern=r"(agent|provider)\s+\w+", is_regex=True, glob="*.py", max_matches=FULL_SCAN
    ),
    # What the agent tool actually does: stop at TOOL_CAP matches.
    "tool: rare": SearchQuery(pattern="needle_marker", max_matches=TOOL_CAP),
    "tool: common": SearchQuery(pattern="return", max_matches=TOOL_CAP),
    "tool: regex": SearchQuery(pattern=r"def \w+_\d+\(", is_regex=True, max_matches=TOOL_CAP),
}


def build_corpus(root: Path, files: int, lines: int) -> int:
    rng = random.Random(42)
    total = 0
    for index in range(files):
        folder = root / f"pkg{index % 40}" / f"mod{index % 7}"
        folder.mkdir(parents=True, exist_ok=True)
        body = []
        for line_no in range(lines):
            if rng.random() < 0.02:
                body.append(f"def handler_{line_no}(self, value):")
            else:
                body.append("    " + " ".join(rng.choices(WORDS, k=rng.randint(3, 12))))
        if index % 500 == 0:
            body.append("needle_marker = True")
        suffix = (".py", ".ts", ".md")[index % 3]
        data = "\n".join(body).encode()
        (folder / f"file{index}{suffix}").write_bytes(data)
        total += len(data)
    return total


def time_engine(
    engine: SearchEngine, root: Path, query: SearchQuery, repeat: int
) -> tuple[float, int]:
    samples = []
    count = 0
    for _ in range(repeat):
        start = time.perf_counter()
        result = engine.search(root, query)
        samples.append(time.perf_counter() - start)
        count = len(result.matches)
    return statistics.median(samples), count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--files", type=int, default=3000)
    parser.add_argument("--lines", type=int, default=300)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()

    engines: list[SearchEngine] = [PythonSearchEngine()]
    try:
        engines.append(load_engine("rust"))
    except ImportError:
        print("Rust engine not installed; benchmarking Python only.\n")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        size = build_corpus(root, args.files, args.lines)
        print(f"Corpus: {args.files} files, {size / 1e6:.1f} MB")
        print(f"Host: {platform.platform()}, Python {platform.python_version()}")
        print(f"Median of {args.repeat} runs (warm cache)\n")
        PythonSearchEngine().search(root, SearchQuery(pattern="warmup"))

        header = f"{'query':<18}" + "".join(f"{e.name:>12}" for e in engines)
        print(header + ("     speedup" if len(engines) > 1 else "") + "   matches")
        for label, query in QUERIES.items():
            timings = [time_engine(e, root, query, args.repeat) for e in engines]
            counts = {count for _, count in timings}
            row = f"{label:<18}" + "".join(f"{t * 1000:>10.1f}ms" for t, _ in timings)
            if len(timings) > 1:
                row += f"{timings[0][0] / timings[1][0]:>11.1f}x"
            row += f"{timings[0][1]:>10}" + ("" if len(counts) == 1 else "  MISMATCH")
            print(row)


if __name__ == "__main__":
    main()
