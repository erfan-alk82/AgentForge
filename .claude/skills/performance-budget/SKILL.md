---
name: performance-budget
description: Profile AgentForge performance and control memory, CPU, GPU and model resource usage.
---

# Performance and Resource Budget

- Measure before optimizing.
- Distinguish I/O-bound latency from CPU-bound work.
- Limit concurrent model requests and agent workers.
- Set explicit timeouts, queue limits and memory budgets.
- Avoid loading multiple large local models simultaneously by default.
- Make model context length and generation limits configurable.
- Keep caches bounded and observable.
- Benchmark end-to-end workflows, not only isolated functions.
- Do not claim Rust improves performance without measurements.
