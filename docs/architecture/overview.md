# Architecture Overview

## Purpose

AgentForge is a local-first multi-agent orchestration platform. It coordinates agent workflows, model providers, tools, persistence, and a web interface.

The architecture is modular but intentionally starts as a **modular monolith**. The first release should be easy to run on a developer workstation without requiring a cluster of services.

## High-level components

```text
React + TypeScript UI
        |
        | HTTP / WebSocket or Server-Sent Events
        v
Python FastAPI application
        |
        +-- Application services
        |
        +-- Workflow orchestration (plain Python)
        |       |
        |       +-- Supervisor / Planner
        |       +-- Specialized agents
        |       +-- Workflow state
        |
        +-- Provider interface
        |       |
        |       +-- Ollama
        |       +-- Optional LiteLLM
        |       +-- Other adapters
        |
        +-- Tool registry + policy enforcement
        |
        +-- Persistence (SQLite initially)
        |
        +-- Optional Rust extension (PyO3)
```

## Responsibilities

### Frontend

The React application is a presentation layer. It displays runs, tasks, agent activity, configuration, and approval requests. It must not contain provider secrets or make privileged tool decisions.

Recommended initial frontend stack:

- React
- TypeScript with strict mode
- Vite
- A typed API client generated from or aligned with the FastAPI OpenAPI schema
- A lightweight component system selected during implementation

Next.js is not required initially because the dashboard is a local application and does not need server-side rendering. Vite keeps the frontend build and deployment simpler.

### Python application

Python owns application-level behavior:

- FastAPI endpoints and request validation.
- Workflow graphs and agent coordination ([workflows](workflows.md)).
- Provider adapters and asynchronous network I/O.
- Configuration and plugin discovery.
- Tool policy checks and approval orchestration.
- Persistence integration and event publication.

Python is selected for its mature AI/LLM ecosystem and integration libraries.

### Rust core

Rust is an optional performance and isolation-oriented component, not a second application backend in the first milestone.

Potential candidates, subject to profiling:

- High-volume event serialization or transformation.
- CPU-heavy parsing and validation.
- Large-scale text or structured-data processing.
- A dedicated process supervisor or restricted execution helper, if a clear security boundary can be established.

Preferred initial integration: a Rust library exposed to Python using PyO3 and maturin. Keep its API narrow and provide a Python fallback where practical.

Do not move ordinary HTTP calls, model orchestration, or simple file operations to Rust merely for perceived speed. Those are unlikely to benefit enough to justify added complexity.

If a future component needs independent scaling or stronger process isolation, it may become a separate Rust service with a documented protocol. That is a later architectural decision.

## Data flow

1. A user creates a task in the React UI or CLI.
2. FastAPI validates the request and creates a run record.
3. The orchestration layer loads the selected workflow.
4. The supervisor/planner decomposes the task into bounded steps.
5. Each agent requests model inference through the provider interface.
6. Tool calls pass through application-enforced permission checks.
7. Sensitive actions pause for human approval.
8. Events and checkpoints are persisted.
9. The UI receives progress events and displays the result.

## Deployment model

Initial deployment is a single-user local installation:

- Python backend process.
- React development server during development; static build for packaged use.
- Ollama as an external local inference service.
- SQLite database in the user data directory.
- Optional Docker Compose for users who prefer containers.

Docker is optional for the first local development workflow. The system should also run directly on Windows, Linux, and macOS where dependencies support it.

## Non-goals for the first release

- Kubernetes or distributed orchestration.
- Autonomous unrestricted shell access.
- Multi-tenant hosted SaaS.
- Mandatory cloud model provider.
- Mandatory Rust compilation for basic usage.
- Running every configured model simultaneously.

## Architectural constraints

- Provider calls must have timeouts and structured errors.
- Workflows must have iteration and token/cost limits.
- Tool authorization must be enforced outside the LLM.
- Run state must be serializable and versioned.
- Public interfaces must use stable schemas.
- Secrets must never be sent to the browser or written to source control.
