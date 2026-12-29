# Configuration Guide

AgentForge has no YAML configuration file. All settings come from environment variables, with built-in defaults used when a variable is unset.

## Configuration sources

Use a predictable precedence order:

1. Built-in defaults (see `backend/agentforge/config.py`).
2. Environment variables for deployment-specific values and secrets.
3. Explicit CLI overrides (where supported).

Avoid storing secrets in files committed to source control. Copy `.env.example` to `.env` and adjust it for local development; Docker Compose reads `.env` automatically.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `AGENTFORGE_HOST` | `127.0.0.1` | API bind address. |
| `AGENTFORGE_PORT` | `8000` | API port. |
| `AGENTFORGE_ALLOWED_ORIGINS` | `http://localhost:5173, http://127.0.0.1:5173` | Comma-separated browser origins allowed to call the API. |
| `AGENTFORGE_ALLOWED_HOSTS` | `localhost, 127.0.0.1` | Comma-separated allowed host names. |
| `AGENTFORGE_EXTERNAL_WORKERS` | empty | Comma-separated external coding-agent CLIs tasks may use: `claude-code`, `codex`. See [Workers](workers.md). |
| `AGENTFORGE_WORKER_TIMEOUT_S` | `1800` | Time limit for one start of an external worker. |
| `AGENTFORGE_AUTH` | `local` | API authentication: `local`, `users` or `off`. See [Authentication](authentication.md). |
| `AGENTFORGE_AUTH_TOKEN` | empty | A fixed local token instead of a new one each start. Keep it secret. |
| `AGENTFORGE_AUTH_SHARED_DIR` | empty | Folder shared with the web server in Docker, where the local token is written. |
| `AGENTFORGE_SESSION_HOURS` | `168` | How long a sign-in lasts. |
| `AGENTFORGE_SECRET_KEY` | empty | Key that encrypts saved secrets; empty uses the OS store or a key file. |
| `AGENTFORGE_IN_CONTAINER` | empty | Set to `1` inside the Docker image; adjusts hints for reaching host model servers. |
| `AGENTFORGE_DATA_DIR` | `data` | Folder for the SQLite file (`agentforge.db`), backups and uploads. |
| `AGENTFORGE_DEFAULT_WORKSPACE` | `<data>/workspace` | Folder used when a task names none. |
| `AGENTFORGE_DATABASE_URL` | empty | A `postgresql://` URL for a shared PostgreSQL database. Empty uses the embedded SQLite file. See [Database](database.md). |
| `AGENTFORGE_WORKSPACE_ROOTS` | empty | Comma-separated folders; when set, every workspace must live under one of them. |
| `AGENTFORGE_MAX_AGENT_STEPS` | `25` | Model turns per run. |
| `AGENTFORGE_MAX_PARALLEL_AGENTS` | `3` | Workflow branches that run at the same time (`1` = one after another). |
| `AGENTFORGE_PROVIDER_TIMEOUT_S` | `120` | Model provider request timeout in seconds. |
| `AGENTFORGE_HEALTH_INTERVAL_S` | `300` | Seconds between token-free provider health probes; `0` turns them off. |
| `AGENTFORGE_COMMAND_TIMEOUT_S` | `120` | Shell command timeout in seconds. |
| `AGENTFORGE_MAX_TOOL_OUTPUT_CHARS` | `16000` | Maximum characters of tool output returned to the model. |
| `AGENTFORGE_SEARCH_ENGINE` | `auto` | `auto` (Rust if installed), `python` or `rust`; also used for scanning. |
| `AGENTFORGE_MEMORY_ENGINE` | `auto` | Memory ranking: `auto` (Rust if installed), `python` or `rust`. |
| `AGENTFORGE_MEMORY_EXTRACT` | `1` | After a task, suggest memories for you to confirm (`0` turns it off). |
| `AGENTFORGE_PROJECTMEM` | `1` | Add the projectmem MCP server on first start and create `.projectmem/` in task folders (`0` disables). |
| `AGENTFORGE_GITHUB_URL` | (github.com) | GitHub Enterprise Server's `https://` address, used for the API, git and links. |
| `AGENTFORGE_GITHUB_CA_FILE` | (system) | PEM file of a private certificate authority. Certificates are always checked. |
| `AGENTFORGE_GITHUB_API` | `https://api.github.com` | GitHub API base URL, if it isn't the address plus `/api/v3`. |
| `AGENTFORGE_SKILLS_REPO` | `affaan-m/ECC` | Skill catalogue GitHub repo (ECC, https://ecc.tools). |
| `AGENTFORGE_SKILLS_REF` | `main` | Branch/ref of the skill catalogue repo. |
| `AGENTFORGE_SKILLS_RAW_BASE` | `https://raw.githubusercontent.com` | Base URL for raw skill files. |
| `AGENTFORGE_PACKAGES_INDEX_URL` | empty | Optional community index of agent packages (an https URL of a JSON file). |

## Compatibility

These names are a contract. See [Compatibility and deprecation](compatibility.md).

## Docker-only variables

Read by `docker compose` and the backend image (`backend/Dockerfile`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `AGENTFORGE_UI_PORT` | `8080` | UI port on `127.0.0.1` (http://localhost:8080). |
| `AGENTFORGE_WORKSPACE` | `./workspace` | Host folder the agent may read/write; mounted at `/workspaces` in the container. |
| `AGENTFORGE_UID` / `AGENTFORGE_GID` | `10001` | Linux host user/group id so files the agent writes are yours. Changing requires a rebuild. |
| `AGENTFORGE_RUST_SEARCH` | `1` | Build the optional Rust search engine into the backend image (`1`) or not (`0`). |
| `AGENTFORGE_BACKEND_MEMORY` | `2g` | Memory limit for the backend container. |
| `AGENTFORGE_IMAGE_PREFIX` | `agentforge` | Image naming used by the release workflow / pulling published images. |
| `AGENTFORGE_VERSION` | `local` | Image tag. |
| `AGENTFORGE_WITH_POSTGRES` | empty | Set to `1` to use a shared PostgreSQL database instead of SQLite. |
| `AGENTFORGE_DB_PASSWORD` | empty | Password for the shared PostgreSQL database. |
| `AGENTFORGE_PROVIDER_TIMEOUT_S` | `120` | Provider timeout (also used by the backend image). |

## Local-only mode

When enabled, the router must reject cloud providers even if they are configured. It must not silently send prompts, files, or tool output to external services.
