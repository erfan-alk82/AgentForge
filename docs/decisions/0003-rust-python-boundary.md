# ADR 0003: Rust and Python Responsibilities

- **Status:** Accepted
- **Date:** 2026-12-05

## Context

The project needs Python's AI ecosystem and Rust's performance and memory-safety strengths. Using two languages adds build, packaging, testing, and contributor complexity.

## Decision

Python is the primary application backend:

- FastAPI and API schemas.
- LangGraph orchestration.
- Model provider adapters and network I/O.
- Configuration, persistence integration, and application services.

Rust is an optional library for measured CPU-bound or isolation-oriented components. The initial integration path is PyO3 with maturin. The Python implementation remains usable without compiling Rust wherever practical.

Do not create a separate Rust network service in the first release. Do not move model calls or ordinary asynchronous I/O to Rust without benchmark evidence.

## Candidate Rust responsibilities

Only after profiling:

- CPU-heavy parsing or transformation.
- High-throughput event encoding.
- Bounded data-processing primitives.
- A small process-control helper, if it provides a defensible isolation boundary.

Actual sandboxing must rely on OS/container security controls; Rust alone does not make arbitrary code execution safe.

## Consequences

### Positive

- Most contributors can work in Python without Rust toolchain setup.
- Performance-sensitive code can be optimized selectively.
- A narrow FFI boundary limits cross-language complexity.

### Negative

- Rust extension builds add platform-specific packaging work.
- Python/Rust boundary requires stable data contracts.
- Debugging across FFI can be harder.

## Revisit when

Benchmarks identify a real bottleneck or a security design requires a separate process boundary.
