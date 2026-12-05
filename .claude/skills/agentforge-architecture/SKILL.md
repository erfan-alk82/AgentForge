---
name: agentforge-architecture
description: Design and review AgentForge architecture, module boundaries and technical decisions.
---

# AgentForge Architecture

- Preserve a modular-monolith architecture initially.
- Keep API, orchestration, providers, agents, memory, tools and security separated.
- Python owns orchestration and provider coordination.
- Rust is an optional library, not a mandatory microservice.
- Define interfaces before adding implementations.
- Avoid circular dependencies and hidden global state.
- Document important trade-offs in docs/decisions using ADRs.
- Do not introduce distributed infrastructure without a demonstrated need.
