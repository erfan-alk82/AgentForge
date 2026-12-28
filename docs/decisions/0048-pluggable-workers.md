# ADR 0048: Pluggable workers, including external coding-agent CLIs

Status: accepted (#87)

## Context

All work ran through AgentForge's own loop. Users may want mature coding agents as workers while
AgentForge keeps approvals, checks and records.

## Decision

- A `Worker` has `run(task)` and `usage`. The native loop and the graph already fit;
  `ExternalWorker` adds external CLIs, built on the loop so that launch approval, audit,
  verification and the spec gate are the same code.
- Only CLIs defined in `agent/workers.py` and enabled by the server's operator
  (`AGENTFORGE_EXTERNAL_WORKERS`) can run. A task chooses among them; it cannot name a command.
- Every start asks a person, whatever the permissions say. Only project owners may use one, for
  single-agent tasks, in a git repository, on the server.
- The child gets the server's environment without any `AGENTFORGE_*` variable.

## What is not the same

AgentForge does not see or approve what the CLI does while it runs: its file changes, commands
and network use follow the CLI's own settings and the user account. The process tree is stopped
on timeout or cancel, but there is **no sandbox** (ADR 0039). Token counts and cost are unknown,
so budgets don't apply and the run is left out of routing figures.
