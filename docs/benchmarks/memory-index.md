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

Python engine, 10,000 items (Windows 11, Python 3.12, local):

| Query | Python |
|---|---:|
| build index | 290 ms |
| rare terms | 0.69 ms |
| common terms | 159.4 ms |
| file path | 0.28 ms |
| folder path | 7.4 ms |
| task (terms + paths) | 44.3 ms |
| decisions for a file | 0.06 ms |

Common-term and task queries grow with the corpus, which is why the Rust
engine exists. The Python vs Rust comparison at 10k / 100k / 1M items is
being measured in the container and will be added here.
