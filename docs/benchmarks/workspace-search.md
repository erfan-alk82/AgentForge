# Benchmark: workspace search (Python vs Rust)

The `search_files` agent tool is the first component with an optional Rust
implementation. This page records why, how it was measured, and the results.

## Why search

Every other agent tool is dominated by I/O we cannot speed up (model calls,
single file reads, shell commands). Searching a whole repository is CPU-bound
(decode + match every line of every file) and the agent may run it many times
per task, so its latency is directly visible to the user.

## Method

- Script: `backend/benchmarks/bench_search.py` (deterministic synthetic corpus:
  3,000 files, 48.4 MB, mixed `.py`/`.ts`/`.md`, 280 folders).
- Each query runs 5 times; the median is reported. The corpus is read once
  before timing, so numbers are warm-cache (OS file cache), which is the
  common case for repeated agent searches.
- "Full scan" queries use an unbounded match cap so every engine reads the
  whole corpus. "Tool" queries use the real tool cap (100 matches).
- Both engines must return identical results; the benchmark flags any
  mismatch and `tests/test_search.py` enforces parity on randomized trees.
- Environment: Docker Desktop on Windows 11 (WSL2 kernel 6.18), 8 CPUs,
  Debian bookworm, Python 3.12.16, Rust 1.100.1, `agentforge-core` 0.1.0
  (release build, abi3 wheel). Reproduce with:

```bash
docker build -f rust/agentforge-core/Dockerfile.bench -t agentforge-bench .
docker run --rm agentforge-bench
```

## Results

| Query | Python | Rust | Speedup | Matches |
|---|---:|---:|---:|---:|
| literal, rare (full scan) | 236.8 ms | 46.0 ms | 5.2× | 6 |
| literal, common (full scan) | 1141.3 ms | 813.2 ms | 1.4× | 274,770 |
| ignore-case (full scan) | 1338.7 ms | 734.3 ms | 1.8× | 275,302 |
| regex (full scan) | 602.5 ms | 92.4 ms | 6.5× | 18,045 |
| regex + glob (full scan) | 521.8 ms | 319.6 ms | 1.6× | 138,556 |
| tool: rare (cap 100) | 211.0 ms | 33.8 ms | 6.2× | 6 |
| tool: common (cap 100) | 1.2 ms | 1.7 ms | ~1× | 100 |
| tool: regex (cap 100) | 3.9 ms | 3.6 ms | ~1× | 100 |

## Reading the numbers

- The cases a user actually waits for — searches that must look through most
  of the tree because matches are rare — are **5–6.5× faster**.
- Queries with hundreds of thousands of hits gain only 1.4–1.8× because the
  cost is creating Python objects for each result at the FFI boundary, not
  matching. The tool caps results at 100, so agents never hit this case.
- Capped queries that hit early finish in a few milliseconds in both engines.
  An earlier Rust version listed the whole tree before searching and was
  10× *slower* here; the walker is now lazy and batches grow from 16 to 256
  files, which fixed it. Keep the "tool" rows in the benchmark to catch
  regressions like that.
- Rust's regex engine runs in linear time. Python's `re` can backtrack
  exponentially on hostile patterns, so the Rust engine is also the safer
  choice for model-supplied regexes.

Windows-native numbers are not recorded yet: building the extension on
Windows needs the MSVC Build Tools or a full MinGW toolchain.
