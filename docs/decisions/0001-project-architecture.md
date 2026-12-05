# ADR 0001: Modular Monolith for the Initial Release

- **Status:** Accepted
- **Date:** 2026-12-05

## Context

AgentForge needs a local-first architecture that is easy to install, debug, contribute to, and run on a personal workstation. Starting with many independently deployed services would increase operational overhead and complicate Windows support.

## Decision

Use a modular monolith for the first releases:

- React + TypeScript + Vite frontend.
- Python + FastAPI application backend.
- LangGraph for workflow orchestration.
- Provider adapters behind a stable interface.
- SQLite for initial local persistence.
- Ollama as the first local inference integration.
- Optional Docker Compose for repeatable deployment.

Keep module boundaries explicit so components can be extracted later if scaling or isolation requirements justify it.

## Consequences

### Positive

- Simple local development and deployment.
- Fewer moving parts.
- Easier testing and debugging.
- Lower resource overhead on modest hardware.

### Negative

- Backend modules share one deployment lifecycle.
- Strong process isolation requires separate execution boundaries.
- Some components may need extraction as the project grows.

## Revisit when

A component has independent scaling, reliability, or security requirements that cannot be met within the modular monolith.
