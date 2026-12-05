# AgentForge

**An open-source, local-first platform for building and orchestrating AI agent teams.**

AgentForge is designed to coordinate multiple AI agents, model providers, tools, and workflows through one extensible system. It prioritizes local execution while allowing optional cloud providers.

> **Project status:** Early design / documentation baseline. Features described in the roadmap are planned unless explicitly marked implemented. Do not treat this repository as production-ready yet.

## Goals

- Coordinate specialized agents through explicit, observable workflows.
- Support local models (starting with Ollama) and optional hosted model providers.
- Route tasks to models according to capability, availability, latency, and configured cost limits.
- Keep provider, orchestration, tools, and user interface independently replaceable.
- Require explicit approval for sensitive actions.
- Make the project approachable for contributors and usable across Windows, Linux, and macOS where dependencies permit.

## Proposed technology stack

| Layer | Technology | Responsibility |
|---|---|---|
| Web UI | React + TypeScript + Vite | Dashboard, task view, agent activity |
| HTTP API | Python + FastAPI | Public API, configuration, integration endpoints |
| Orchestration | Python + LangGraph | Planning, workflow state, agent coordination |
| Model gateway | Python provider adapters; optional LiteLLM integration | Unified model calls, retries, provider routing |
| Performance core | Rust library, exposed to Python with PyO3/maturin | Only measured CPU-bound components |
| Persistence | SQLite initially | Local configuration, runs, checkpoints, audit metadata |
| Local inference | Ollama initially | Running local language models |
| Packaging | Docker Compose optional | Reproducible service deployment |

The Rust component is deliberately a **library first**, not a separate network service. This keeps the initial deployment simple. Rust should only be introduced where benchmarks demonstrate a meaningful benefit or where strong process isolation is needed. Python remains the orchestration and integration layer.

## Repository layout

- `src/agentforge/`: Python application and orchestration.
- `rust/`: optional Rust crate for performance-sensitive primitives.
- `frontend/`: React + TypeScript application.
- `configs/`: user-editable agent, provider, and system configuration.
- `prompts/`: versioned prompt templates.
- `workflows/`: declarative workflow examples.
- `docs/`: architecture, setup, and contributor documentation.
- `infra/`: Docker and setup scripts.
- `tests/`: unit, integration, and end-to-end tests.

## Quick start

The initial milestone is focused on a working local backend and one model provider. Installation instructions will be added as the first runnable release is implemented.

Planned development prerequisites:

- Python 3.12+
- Node.js LTS and npm
- Rust stable toolchain (only required to build the optional Rust extension)
- Ollama (for local inference)
- Git

See:
- [Architecture overview](docs/architecture/overview.md)
- [Installation guide](docs/guides/installation.md)
- [Roadmap](ROADMAP.md)
- [Contributing](CONTRIBUTING.md)

## Design principles

1. **Local-first, not local-only:** local execution is the default; cloud services are opt-in.
2. **Provider neutrality:** agents depend on a model interface, not a vendor SDK.
3. **Explicit workflows:** task delegation and hand-offs are inspectable and testable.
4. **Human control:** sensitive operations require approval.
5. **Least privilege:** tools receive only the access they need.
6. **Measured optimization:** do not add Rust or distributed infrastructure without evidence.
7. **Honest capabilities:** documentation distinguishes implemented, experimental, and planned features.

## Security

Never commit API keys, credentials, personal data, model weights, local databases, or private logs. Review [SECURITY.md](SECURITY.md) before exposing the API or enabling tools that can modify files or execute code.

## License

The intended license is Apache-2.0. Add the complete, unmodified Apache License 2.0 text to `LICENSE` before publishing the repository.
