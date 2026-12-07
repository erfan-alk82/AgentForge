# Benchmark: workspace scanning (Python vs Rust)

Workspace statistics (the Workspaces overview) and `find_files` (the agent tool
and the file finder) walk the whole workspace. Both have a pure-Python reference
and an optional Rust implementation (`rust/agentforge-core/src/scan.rs`) that
walks directories in parallel with rayon. `tests/test_scan.py` checks that both
return identical results.

## Setup

- Linux container (`rust:1-bookworm`), 8 CPUs, Python 3.12, release build.
- Generated tree: 60,000 files of 0–2,000 bytes, 8 extensions, nested 1–5
  folders deep (script: `bench_scan.py`, kept out of the repository).
- Warm OS cache; median of 5 runs after one warm-up run.

## Results (2026-12-07)

| Operation | Python | Rust | Speed-up |
|---|---:|---:|---:|
| `stats` (files, folders, bytes, sizes per type) | 1,451 ms | 200 ms | 7.3× |
| `find *.rs` (wildcard on names) | 1,405 ms | 176 ms | 8.0× |
| `find d3/d7` (path fragment) | 1,348 ms | 172 ms | 7.8× |

## Reading the numbers

- Both engines are bound by directory listing and `stat` calls; Rust wins by
  doing them in parallel and without per-entry Python objects.
- On a cold cache or a slow disk the gap shrinks, because the disk dominates.
- Windows was not measured (no MSVC toolchain on the development machine); the
  Docker image is where the Rust engine is built and used by default.
- Below a few thousand files both finish in milliseconds, so the Python
  fallback is fine for small workspaces.
