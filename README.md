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

- `backend/`: Python package `agentforge` — FastAPI API, provider adapters, agent runtime, SQLite storage.
- `frontend/`: React + TypeScript + Vite console.
- `docs/`: architecture, setup, and contributor documentation.

Planned (not yet present): `rust/` optional performance crate, `configs/`, `prompts/`, `workflows/`, `infra/`.

## What works today (v0.1 preview)

- Connect an AI provider from the UI: any OpenAI-compatible API (OpenAI, OpenRouter, Groq, Ollama, LM Studio, vLLM, …) or Anthropic. Keys are stored in the local SQLite database and never returned to the browser.
- Give the agent a task and a workspace folder. It can list and read files on its own; **every file write and every shell command waits for your approval** in the UI.
- Watch the run live (Server-Sent Events), approve or reject actions with an optional note, stop a run at any time.

Limits to know: commands run as your user account inside the workspace folder (PowerShell on Windows, `sh` elsewhere). This is not a sandbox — approval is the safety control, so read each command before approving. File tools cannot leave the workspace; shell commands can, which is why they always require approval.

## Quick start

Prerequisites: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js 20+ and npm.

Start the API (listens on `127.0.0.1:8000`):

```bash
cd backend
uv sync
uv run python -m agentforge
```

In a second terminal, start the UI (http://127.0.0.1:5173):

```bash
cd frontend
npm install
npm run dev
```

Open the UI, choose **AI providers → Add provider**, paste your API key (or pick Ollama / LM Studio for a local model), press **Test**, then go to **New task**.

Tool calling is required, so pick a model that supports function calling.

Configuration (environment variables, all optional):

| Variable | Default | Purpose |
|---|---|---|
| `AGENTFORGE_HOST` / `AGENTFORGE_PORT` | `127.0.0.1` / `8000` | API bind address |
| `AGENTFORGE_DATA_DIR` | `data` | SQLite database location |
| `AGENTFORGE_DEFAULT_WORKSPACE` | `<data>/workspace` | Folder used when a task names none |
| `AGENTFORGE_MAX_AGENT_STEPS` | `25` | Model turns per run |
| `AGENTFORGE_COMMAND_TIMEOUT_S` | `120` | Shell command timeout |
| `AGENTFORGE_ALLOWED_ORIGINS` | Vite dev origins | Browser origins allowed to call the API |

Run the checks:

```bash
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm test && npm run build
```

See:
- [Architecture overview](docs/architecture/overview.md)
- [Security model](docs/architecture/security-model.md)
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
