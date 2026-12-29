# Running AgentForge with Docker

Docker is the easiest way to run the whole stack, and the safest way to let the
agent work: it only sees the folder you mount, and its shell commands run in a
Linux container instead of on your computer.

## Quick start

```bash
cp .env.example .env        # optional: adjust ports, workspace folder, limits
docker compose up -d --build
```

Open http://localhost:8080, add an AI provider, then start a task.

Stop with `docker compose down`. Your providers, runs and settings live in the
`agentforge-data` volume and survive restarts and rebuilds.
`docker compose down -v` deletes them.

Team tasks that were running when the stack stopped show **Continue** on their page and
continue after their last finished step.

## What runs

| Service | Image | Reachable at |
|---|---|---|
| `frontend` | nginx (unprivileged) serving the UI and proxying `/api` | `127.0.0.1:8080` only |
| `backend` | FastAPI + agent runtime (+ Rust search engine) | internal network only |
| `ollama` (optional) | local model server | internal: `http://ollama:11434/v1` |

The API is never published on the host. The UI is bound to `127.0.0.1`, so it is
not reachable from your network.

## Workspaces

The host folder in `AGENTFORGE_WORKSPACE` (default `./workspace`) is mounted at
`/workspaces`. The agent cannot see anything else. In the UI, pick a workspace
from the list; every folder under `/workspaces` can be added with one click.

To give the agent a project, put it (or a copy) inside that folder, or point
`AGENTFORGE_WORKSPACE` at your projects directory.

**Linux hosts:** the container user must own the files it edits. Set
`AGENTFORGE_UID`/`AGENTFORGE_GID` in `.env` to the output of `id -u` / `id -g`
and rebuild (`docker compose build backend`). Docker Desktop on Windows and
macOS does not need this.

## Connecting models

- **Cloud APIs** (OpenAI, Anthropic, DeepSeek, OpenRouter, Groq): add them in the
  UI with your API key. Keys are stored in the data volume, never in files.
- **Ollama / LM Studio on your computer:** use `http://host.docker.internal:11434/v1`
  (Ollama) or `http://host.docker.internal:1234/v1` (LM Studio). Inside a container,
  `localhost` means the AgentForge container itself; the presets handle this.
- **Bundled Ollama:** `docker compose --profile ollama up -d`, then
  `docker compose exec ollama ollama pull qwen2.5-coder:7b` and use
  `http://ollama:11434/v1`.

## Development (hot reload)

```bash
docker compose -f compose.yaml -f compose.dev.yaml up --build
```

UI with hot reload on http://localhost:5173, API docs on
http://localhost:5173/docs (the UI server adds the [API token](authentication.md)). Source folders are mounted into the containers.

## Hardening already applied

- Non-root users, read-only root filesystems, all Linux capabilities dropped,
  `no-new-privileges`, memory and process limits on the backend.
- Content-Security-Policy and other security headers from nginx.
- Host and Origin checks in the API; cross-site requests are rejected.
- OS security updates applied at image build time; CI scans images with Trivy.

The container is a strong boundary for files outside the workspace, but
commands still run with network access. Keep approving each command
consciously.

## Troubleshooting

- `docker compose ps` shows health; `docker compose logs backend` shows errors.
- Smoke-test a running stack: `sh scripts/smoke-test.sh`.
- Port 8080 busy: set `AGENTFORGE_UI_PORT` in `.env`.
- Build without the Rust engine (faster first build): `AGENTFORGE_RUST_SEARCH=0`.
