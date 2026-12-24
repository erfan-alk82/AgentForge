# Rust acceleration (optional)

`rust/agentforge-core` is a native extension for a few CPU-bound jobs. AgentForge works fully
without it: each job has a Python implementation that is the reference, and tests require
both to return identical results.

## What it accelerates

| Job | Used by | Setting | Parity test |
| --- | --- | --- | --- |
| Text search | the `search_files` tool | `AGENTFORGE_SEARCH_ENGINE` | `tests/test_search.py` |
| Folder walking | `find_files`, the workspace overview | `AGENTFORGE_SEARCH_ENGINE` | `tests/test_scan.py` |
| Memory ranking | memory recall | `AGENTFORGE_MEMORY_ENGINE` | `tests/test_memory_index.py` |

Each setting is `auto` (default: Rust when installed), `python`, or `rust` (the extension
must be installed).

## Installing

You need [uv](https://docs.astral.sh/uv/) and a Rust toolchain ([rustup](https://rustup.rs)).
On Windows also install the Visual Studio Build Tools with "Desktop development with C++".
The commands are the same on Windows and Linux:

```powershell
cd backend
```

```powershell
uv sync --group rust
```

Restart the server. To make sure the extension is really used, set
`AGENTFORGE_SEARCH_ENGINE=rust`: the server then fails to start if it cannot load it.

## Benchmark method

Numbers are recorded per job, with their environment, in:

- [workspace search](../benchmarks/workspace-search.md)
- [workspace scanning](../benchmarks/workspace-scan.md)
- [memory ranking](../benchmarks/memory-index.md)

The rules they follow:

- Rust is added only where a measurement shows that CPU time is the cost
  ([ADR 0003](../decisions/0003-rust-python-boundary.md),
  [ADR 0007](../decisions/0007-rust-workspace-search.md)).
- Inputs are generated deterministically, timings are medians of repeated runs, and both
  engines must return the same results.
- Cases where Rust gains little are reported too.
- A result holds for the machine and data it was measured on. The scan script is not in the
  repository, so those numbers cannot be reproduced from it.

To run the two scripts that are, in `backend/`:

```powershell
uv run --group rust python benchmarks/bench_search.py --files 1000 --repeat 3
```

```powershell
uv run --group rust python benchmarks/bench_memory.py --sizes 10000 --repeat 3
```

The `Benchmarks` GitHub workflow runs them by hand before a release. Timings on shared
runners are noisy, so it never fails on a slow result.
