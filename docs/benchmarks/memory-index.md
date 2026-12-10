# Benchmark: memory index (Python vs Rust)

Memory ranking ([ADR 0011](../decisions/0011-memory-graph.md)) runs on every
task start, every `recall` call and every file change an agent makes (the
decision guard). This page records how it is measured.

## Method

- Script: `backend/benchmarks/bench_memory.py`. A deterministic synthetic
  corpus with a Zipf vocabulary, realistic paths and links, at 10,000,
  100,000 and 1,000,000 items.
- Queries: rare terms, common terms, a file path, a folder path, a whole task
  (terms and paths), and the decisions for one file. Medians of repeated runs;
  the build time is reported separately.
- Both engines must return identical results; `tests/test_memory_index.py`
  enforces this on random corpora.
- Reproduce (Linux container, release build of `agentforge-core`):

```bash
docker build -f rust/agentforge-core/Dockerfile.bench -t agentforge-bench .
docker run --rm agentforge-bench
```

Or Python only: `cd backend && uv run python benchmarks/bench_memory.py --sizes 10000`.

## Results

Docker Desktop on Windows 11 (WSL2), Python 3.12.16, release build of
`agentforge-core`. The 12 parity seeds passed in the same run.

| Query | 10k Python | 10k Rust | 100k Python | 100k Rust | 1M Python | 1M Rust |
|---|---:|---:|---:|---:|---:|---:|
| build index | 0.29 s | 0.14 s | 3.27 s | 1.78 s | 45.3 s | 23.9 s |
| rare terms | 0.40 ms | 0.17 ms | 7.6 ms | 0.87 ms | 35.2 ms | 4.9 ms |
| common terms | 115.7 ms | 13.8 ms | 1,824 ms | 161 ms | 35,206 ms | 2,801 ms |
| file path | 0.25 ms | 0.07 ms | 6.3 ms | 0.62 ms | 42.2 ms | 3.7 ms |
| folder path | 5.5 ms | 1.1 ms | 17.6 ms | 3.8 ms | 224 ms | 23.8 ms |
| task (terms + file) | 38.1 ms | 3.5 ms | 561.5 ms | 37.4 ms | 9,647 ms | 673 ms |

Rust is 8–15× faster on the queries a task actually runs (common terms,
whole task) and about 2× faster to build. A realistic workspace holds
hundreds to a few thousand items, where Python stays well under 50 ms per
task; the default stays `auto`, so Rust is used when installed and Python
remains a complete fallback. The decision guard no longer uses the index
(it checks the workspace's active decisions directly), so it is not listed.
