# AgentForge

**An open-source, local-first platform for building and orchestrating AI agent teams.**

<p align="center">
  Built with Rust, Python, and React.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Rust-Core-orange?logo=rust" alt="Rust Core">
  <img src="https://img.shields.io/badge/Python-AI%20Service-blue?logo=python" alt="Python AI Service">
  <img src="https://img.shields.io/badge/React-Frontend-61DAFB?logo=react&logoColor=black" alt="React">
  <img src="https://img.shields.io/badge/License-MIT-green" alt="MIT License">
  <img src="https://img.shields.io/github/v/tag/erfan-alk82/AgentForge?sort=semver&label=Version" alt="Latest version">
  <img src="https://img.shields.io/badge/Status-Stable-brightgreen" alt="Stable">
</p>

---

AgentForge is designed to coordinate multiple AI agents, model providers, tools, and workflows through one extensible system. It prioritizes local execution while allowing optional cloud providers.

> **Project status:** v1.0, the first stable release. The HTTP API, configuration, command line and your data follow a [compatibility policy](docs/guides/compatibility.md). [What works today](#what-works-today) is listed below, [supported platforms](docs/guides/supported-platforms.md) says what is tested, and [roadmap](ROADMAP.md) items are planned unless marked done.

## Goals

- Coordinate specialized agents through explicit, observable workflows.
- Support local models (starting with Ollama) and optional hosted model providers.
- Route tasks to models according to capability, availability, latency, and configured cost limits.
- Keep provider, orchestration, tools, and user interface independently replaceable.
- Require explicit approval for sensitive actions.
- Make the project approachable for contributors and usable across Windows, Linux, and macOS where dependencies permit.

## Proposed technology stack

| Layer            | Technology                                             | Responsibility                                         |
| ---------------- | ------------------------------------------------------ | ------------------------------------------------------ |
| Web UI           | React + TypeScript + Vite                              | Dashboard, task view, agent activity                   |
| HTTP API         | Python + FastAPI                                       | Public API, configuration, integration endpoints       |
| Orchestration    | Python                                                 | Planning, workflow state, agent coordination           |
| Model gateway    | Python provider adapters; optional LiteLLM integration | Unified model calls, retries, provider routing         |
| Performance core | Rust library, exposed to Python with PyO3/maturin      | Only measured CPU-bound components                     |
| Persistence      | SQLite initially                                       | Local configuration, runs, checkpoints, audit metadata |
| Local inference  | Ollama initially                                       | Running local language models                          |
| Packaging        | Docker Compose optional                                | Reproducible service deployment                        |

The Rust component is deliberately a **library first**, not a separate network service. This keeps the initial deployment simple. Rust should only be introduced where benchmarks demonstrate a meaningful benefit or where strong process isolation is needed. Python remains the orchestration and integration layer.

## Repository layout

- `backend/`: Python package `agentforge` — FastAPI API, provider adapters, agent runtime, SQLite storage.
- `frontend/`: React + TypeScript + Vite console.
- `rust/agentforge-core/`: optional Rust accelerators (workspace search), exposed to Python via PyO3.
- `docs/`: architecture, decisions, benchmarks, setup, and contributor documentation.

Planned (not yet present): `configs/`, `prompts/`, `workflows/`, `infra/`.

## What works today

- Connect an AI provider from the UI: any OpenAI-compatible API (OpenAI, OpenRouter, Groq, Ollama, LM Studio, vLLM, …) or Anthropic. Keys are stored in the local SQLite database and never returned to the browser.
- Give the agent a task and a workspace folder. It can list, read and search files on its own; **every file write, file edit and shell command waits for your approval** in the UI.
- Edits and overwrites show a diff in the approval prompt, so you approve the exact change.
- Watch the run live (Server-Sent Events), approve or reject actions with an optional note, stop a run at any time, and see the tokens each run used.

Agent tools: `list_directory`, `read_file`, `find_files`, `search_files` (no approval needed); `write_file`, `edit_file`, `run_command` (always need approval). Team agents also get `delegate_task`, agents with skills get `read_skill`, and every agent gets `recall` and `remember` for workspace memory (all without approval).

- **Two modes per task:** _Single agent_ (fast) or _Team_: a planner breaks the task into steps, an executor does each step, and a reviewer checks the result with read-only tools and can send it back for one round of fixes. You see the plan as a live checklist. Approval rules are the same in both modes ([ADR 0008](docs/decisions/0008-team-workflow-without-langgraph.md)).
- **Agents and workflows:** add, edit and remove agents (role, model, instructions, tools, default skills). Build several **workflows** on a visual canvas: which agents work, each one's job, and who hands off to whom. Every agent sees its teammates and can delegate a subtask to an agent later in the flow ([ADR 0009](docs/decisions/0009-workflow-graphs-and-delegation.md)). Every task shows its agents, their models, status and token use.
- **Workflow studio:** a full-screen graph editor (React Flow): drag agents from a palette onto the canvas, connect steps by dragging between handles (loops are refused), box-select, delete, duplicate, undo/redo, auto-arrange, zoom, mini-map and snap to grid. Team tasks show their workflow as a live graph.
- **Files with a task:** attach files from your computer (or drop them on the task box) and pick files from the workspace. Uploads are saved under `.agentforge/uploads/` in the workspace; text content is given to the agents up front.
- **Chat:** plain conversations with any connected model, streamed as the model writes (stop any time; nothing is saved from a stopped or failed reply). No tools, nothing on disk changes. Turn any message into a task in one click.
- **Approvals and access:** in Settings, choose for file changes, shell commands and GitHub actions whether agents must ask (default), may act without asking, or may not do it at all. Any task can override the defaults. With commands on Auto, only commands that are understood and stay inside the workspace run unasked; deletions, installs, unfamiliar programs and destructive commands still ask, and file writes follow the file-change setting ([ADR 0030](docs/decisions/0030-auto-mode-shell-commands.md)).
- **Command rules and audit log:** a project owner can forbid or pre-approve commands by pattern, and reads or exports what agents did, how it was decided and how it ended ([ADR 0034](docs/decisions/0034-command-rules-and-audit-log.md)). Rules read the command line; they are not a sandbox.
- **Skills:** a marketplace across sources: the built-in [ECC](https://ecc.tools) catalogue plus GitHub repositories, local folders and JSON registries you add. Preview shows source, author, licence and warnings (e.g. shell commands); GitHub installs are pinned to a commit, with update checks ([guide](docs/guides/skills.md)). Or write your own. Attach skills to a task, or give them to an agent by default and it loads them when they fit ([ADR 0010](docs/decisions/0010-skills-from-ecc.md)).
- **Memory:** each workspace remembers decisions, mistakes and fixes, important files and goals, with their source and confidence. Agents get the relevant items in their brief (with the reason), look up more with `recall`, and record what they learn with `remember`. After a task, AgentForge also suggests memories from what happened. Agents' unsure or conflicting items, and every suggestion, wait for you on the Memory page. A memory you share reaches every folder of the project, also on other devices ([ADR 0044](docs/decisions/0044-team-memory.md)). Changing a file that a recorded decision covers always asks for approval and shows the decision ([guide](docs/guides/memory.md)).
- **Continue and context:** continue a finished task in the same folder, or attach up to 5 earlier tasks as context for a new one.
- **GitHub:** connect a personal access token (Integrations). Agents can read repos, issues and PRs, clone and push branches, and open issues and pull requests; every change on GitHub needs your approval. The token is never shown to models.
- **MCP servers:** add local [MCP](https://modelcontextprotocol.io) servers (Integrations), discover their tools and choose for each tool Off (default), Ask or Auto. Only executors get them; environment values (tokens) are never shown to the browser or models ([guide](docs/guides/mcp.md)).
- **Monitoring:** task and token statistics, recent failures, and live CPU, memory and disk usage.
- **Small local models:** tool calls written as JSON text (common with small Ollama models) are executed instead of being mistaken for a final answer.
- **Workspaces:** save folders by name, browse to (and create) a folder, or clone a GitHub repository. Each workspace shows its size and file types, git branch and changes, files with a preview, and its tasks; choose which one is the default. With `AGENTFORGE_WORKSPACE_ROOTS` set (always `/workspaces` in Docker), the agent can never be pointed outside those folders.

Limits to know: commands run as your user account inside the workspace folder (PowerShell on Windows, `sh` elsewhere). This is not a sandbox — approval is the safety control, so read each command before approving. File tools cannot leave the workspace; a test or script that a command runs can, so reading commands is a safety net and not a boundary. A timeout or cancel stops a command and what it started, which is not isolation ([ADR 0039](docs/decisions/0039-command-isolation.md)).

## Quick start

### With Docker (recommended)

```bash
docker compose up -d --build
```

Open http://localhost:8080. The agent can only see the `./workspace` folder (mounted at `/workspaces`), and its commands run in a Linux container. See the [Docker guide](docs/guides/docker.md) for models on your computer (Ollama, LM Studio), hot reload and hardening details.

### Without Docker

Every API route except the health check needs credentials. On your own machine the UI handles that for you; see [authentication](docs/guides/authentication.md) before other people or devices use the server.

Prerequisites: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js 22+ and npm.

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

To compare models and tiers on a fixed set of tasks, see [Comparing models](docs/guides/evaluation.md).

Configuration (environment variables, all optional):

| Variable                                           | Default                 | Purpose                                                                |
| -------------------------------------------------- | ----------------------- | ---------------------------------------------------------------------- |
| `AGENTFORGE_HOST` / `AGENTFORGE_PORT`              | `127.0.0.1` / `8000`    | API bind address                                                       |
| `AGENTFORGE_DATA_DIR`                              | `data`                  | SQLite database location                                               |
| `AGENTFORGE_DEFAULT_WORKSPACE`                     | `<data>/workspace`      | Folder used when a task names none                                     |
| `AGENTFORGE_MAX_AGENT_STEPS`                       | `25`                    | Model turns per run                                                    |
| `AGENTFORGE_MAX_PARALLEL_AGENTS`                   | `3`                     | Workflow branches that run at the same time (`1` = one after another)  |
| `AGENTFORGE_COMMAND_TIMEOUT_S`                     | `120`                   | Shell command timeout                                                  |
| `AGENTFORGE_ALLOWED_ORIGINS`                       | Vite dev origins        | Browser origins allowed to call the API                                |
| `AGENTFORGE_SEARCH_ENGINE`                         | `auto`                  | `auto` (Rust if installed), `python` or `rust`; also used for scanning |
| `AGENTFORGE_MEMORY_ENGINE`                         | `auto`                  | Memory ranking: `auto` (Rust if installed), `python` or `rust`         |
| `AGENTFORGE_MEMORY_EXTRACT`                        | `1`                     | After a task, suggest memories for you to confirm (`0` turns it off)   |
| `AGENTFORGE_SKILLS_REPO` / `AGENTFORGE_SKILLS_REF` | `affaan-m/ECC` / `main` | Skill catalogue on GitHub                                              |

See [supported platforms](docs/guides/supported-platforms.md).

### Check your setup

```powershell
uv run agentforge doctor
```

Run it in `backend`. See [the doctor guide](docs/guides/doctor.md).

### Use it from a terminal

```powershell
uv run agentforge run "Summarize the README" --local
```

See [the command line guide](docs/guides/cli.md).

### Optional: more providers through LiteLLM

AgentForge talks to OpenAI-compatible APIs and Anthropic natively. For other services (Gemini, Vertex AI, Bedrock, Azure, Cohere, Mistral, …) install the optional [LiteLLM](https://github.com/BerriAI/litellm) adapter:

```bash
cd backend
uv sync --group litellm
```

Then add a provider with the API format **LiteLLM** and a model such as `gemini/gemini-2.0-flash`; the base URL is only needed for a proxy. LiteLLM is pinned to an exact version and not part of the base install or the Docker image.

### Optional: Rust search engine

`search_files`, `find_files`, the workspace overview and memory ranking have an optional Rust implementation (`rust/agentforge-core`): parallel and parity-tested against the Python engine ([search](docs/benchmarks/workspace-search.md), [scan](docs/benchmarks/workspace-scan.md) and [memory](docs/benchmarks/memory-index.md) benchmarks). Everything works without it.

```bash
cd backend
uv sync --group rust
```

This needs a Rust toolchain ([rustup](https://rustup.rs)). On Windows also install the Visual Studio Build Tools with "Desktop development with C++". The Python and Rust engines are tested to return identical results. See the [benchmark](docs/benchmarks/workspace-search.md) and [ADR 0007](docs/decisions/0007-rust-workspace-search.md).

Run the checks:

```bash
cd backend && uv run pytest && uv run ruff check .
cd frontend && npm test && npm run build
```

See:

- [All documentation](docs/README.md), starting with the [user guide](docs/guides/user-guide.md)
- [Examples](examples/README.md)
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

AgentForge is released under the MIT License. See `LICENSE` for the full text.
