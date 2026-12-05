# ADR 0007: First Rust component — workspace search

- **Status:** Accepted
- **Date:** 2026-12-05
- **Builds on:** [ADR 0003](0003-rust-python-boundary.md)

## Context

ADR 0003 allows Rust only for measured CPU-bound bottlenecks, behind a narrow
PyO3 boundary, with a Python fallback. The `search_files` agent tool scans
whole workspaces; the pure-Python engine took 0.2–1.3 s per search on a
3,000-file / 48 MB corpus (see
[the benchmark](../benchmarks/workspace-search.md)).

## Decision

- Add `rust/agentforge-core`, a library crate with no Python dependency in its
  core logic and a thin PyO3 module (`agentforge_core.search`) behind the
  `python` feature, built as one abi3 wheel for CPython ≥ 3.11.
- The pure-Python engine (`agentforge/agent/search.py`) is the reference
  implementation and the fallback. The Rust engine must return identical
  results; `tests/test_search.py` enforces this.
- Selection: `AGENTFORGE_SEARCH_ENGINE=auto` (default) uses Rust when the
  extension is importable, otherwise Python. `python` / `rust` force one.
- Installation is opt-in: `uv sync --group rust`. A plain `uv sync` never
  needs a Rust toolchain.

## Consequences

- Rare-match and regex searches are 5–6.5× faster; result-heavy scans
  1.4–1.8×; capped early-hit searches unchanged.
- Model-supplied regexes run on a linear-time engine when Rust is present.
- Contributors changing search semantics must update both engines; the parity
  suite fails otherwise.
- Building on Windows requires MSVC Build Tools (or a full MinGW toolchain);
  Linux/macOS need only `rustup`. CI builds and parity-tests the crate on Linux.
