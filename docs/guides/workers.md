# Workers

A single-agent task is done by AgentForge's own loop (`native`), or by an external coding-agent
CLI that you enable on the server.

| Worker | Command run | Needs |
| --- | --- | --- |
| `claude-code` | `claude -p --permission-mode acceptEdits` | Claude Code installed on the server |
| `codex` | `codex exec --sandbox workspace-write -` | Codex CLI installed on the server |

Each CLI must be signed in, or given an API key, that **allows automated use**. A paid chat
subscription may not include it: check the provider's terms before enabling one. The command
lines are not exercised against the real tools in CI; check them against your installed version.

## Enable

```powershell
$env:AGENTFORGE_EXTERNAL_WORKERS = "claude-code"
```

Restart the server, then choose the worker when you start a task, or send `"worker":
"claude-code"` to `POST /api/v1/runs`. `GET /api/v1/workers` lists what is enabled and installed.

## Read this before approving

The approval covers *starting* the CLI with that prompt in that folder. After that it works on
its own, as the server's user, without a sandbox: AgentForge cannot stop a single action inside
it. Use a tracked task, which gets its own worktree, and review the changes. The project's test
and lint commands still have to pass, and the spec gate still applies.
