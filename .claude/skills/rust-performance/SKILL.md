---
name: rust-performance
description: Build optional Rust components and Python bindings with PyO3 and maturin.
---

# Rust Performance Layer

- Use Rust only when profiling identifies a meaningful CPU-bound bottleneck.
- Keep the Python implementation as a working fallback where practical.
- Expose small, stable interfaces through PyO3.
- Use maturin for Python package integration.
- Avoid unnecessary unsafe code; document and justify any unsafe block.
- Handle errors explicitly and convert them into useful Python exceptions.
- Benchmark against the Python implementation before claiming improvement.
- Keep Rust optional for the base AgentForge installation.
