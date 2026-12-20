# Configuration Guide

> Configuration schemas are provisional until v0.1.0 is implemented.

## Configuration sources

Use a predictable precedence order:

1. Built-in defaults.
2. Project configuration files.
3. Environment variables for deployment-specific values and secrets.
4. Explicit CLI overrides.

Avoid storing secrets in YAML files committed to source control.

## Example system configuration

```yaml
app:
  name: AgentForge
  environment: development
  host: 127.0.0.1
  port: 8000

orchestration:
  engine: langgraph
  max_workflow_steps: 20
  max_parallel_model_calls: 1

storage:
  backend: sqlite
  path: ./data/agentforge.db

models:
  default_provider: ollama
  local_only: true

security:
  require_approval_for:
    - shell_execution
    - file_deletion
    - external_publication
  filesystem:
    workspace_only: true
```

## Environment variables

Use `.env.example` to document variable names without real credentials. The backend should validate required values at startup and provide actionable errors.

## Database

| Variable | Default | Meaning |
| --- | --- | --- |
| `AGENTFORGE_DATA_DIR` | `data` | Folder for the SQLite file (`agentforge.db`), backups and uploads. |
| `AGENTFORGE_DATABASE_URL` | empty | A `postgresql://` URL for a shared database. Empty uses the SQLite file. |

One setting switches between the embedded file, a local PostgreSQL server and a hosted one.
See [Database](database.md) for the URL format, TLS, and `agentforge doctor`.

## Local-only mode

When enabled, the router must reject cloud providers even if they are configured. It must not silently send prompts, files, or tool output to external services.
