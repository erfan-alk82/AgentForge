# Security Model

## Threat model

AgentForge may process untrusted user prompts, retrieved web content, files, tool output, and model-generated instructions. A malicious or compromised input may attempt to influence an agent into taking unauthorized actions.

Primary assets:

- User files and project workspaces.
- Provider credentials.
- Local model and application configuration.
- Run history and memory.
- External accounts accessed through tools.

## Trust boundaries

1. Browser UI to local API.
2. API/orchestrator to model provider.
3. Agent runtime to tool execution.
4. Tool process to filesystem and network.
5. Retrieved content to model context.
6. Optional cloud provider boundary.

## Required controls

- A device runner acts only for its owner's tasks and every change on it asks ([ADR 0019](../decisions/0019-server-and-device-runners.md)).
- Secrets are encrypted in the database with a key kept outside it ([ADR 0018](../decisions/0018-encrypted-secrets-and-per-user-keys.md)).
- Project roles separate people's data, and changing requests are audited ([ADR 0017](../decisions/0017-projects-and-roles.md)). Roles are not an OS sandbox.
- Authentication on every route except health ([ADR 0016](../decisions/0016-api-authentication.md)); `AGENTFORGE_AUTH=users` when other people can reach the server.
- Strict input validation.
- Per-tool allowlists and permission checks.
- Workspace path canonicalization and traversal protection.
- Approval for high-impact actions.
- Timeouts, output limits, and cancellation.
- Secret redaction.
- Audit events for tool calls and approval decisions.
- Network restrictions where feasible.
- Isolation for untrusted code execution.

## Prompt injection

Prompt instructions are not a security boundary. Retrieved documents and webpages must be labeled as untrusted data. A model may recommend an action, but the application must independently authorize it.

## Code execution

A subprocess launched under the same user account can often access that user's files and credentials. It is not a secure sandbox. For untrusted code, use a properly restricted container or OS sandbox with limited mounts, non-root identity, resource limits, and network policy. If those controls are unavailable, disable arbitrary code execution.

AgentForge does not meet this yet: the `run_command` tool is on, and outside Docker its only control
is approval. The table below says what that leaves open.

## Threats to tool execution

Outside Docker, commands run as your user account. Approval is the control; nothing below is
an OS sandbox ([ADR 0039](../decisions/0039-command-isolation.md)).

| Threat | How it arrives | What limits it now | What stays open |
| --- | --- | --- | --- |
| Prompt injection | Workspace files, tool output, GitHub text, MCP results and memory reaching the model. There is no built-in web browsing; web content arrives through MCP servers and commands. | Changes and commands need approval by default. On Auto, only understood commands run unasked (ADR 0030). Command rules can deny (ADR 0034). | A person can approve a harmful command. Tests, scripts, build tools and hooks run whatever the workspace contains. |
| Malicious skills | A skill from a registry or repository tells the agent to do harm. | Scan and confirmation before saving (ADR 0029); the same approvals as any other instruction. | Pattern scanning misses things. It is a warning aid. |
| Exfiltration | A command or tool sends files or keys elsewhere. | Approval; secrets saved in AgentForge are encrypted and redacted from the audit log. | Commands have your network access and environment, and can read what your account can read. |
| Runaway or leftover processes | A command hangs, is cancelled, or starts helpers. | Timeout and cancel stop the command and what it started; output is capped. | Processes that leave the tree; no CPU or memory limit outside Docker. |

With Docker Compose the backend runs as a non-root user with a read-only root filesystem, no
capabilities and memory and process limits, and sees one mounted workspace. Commands there
still have network access, and run as the same user as the backend, so AgentForge's own data
is not separated from them.

## Default posture

- Localhost-only API.
- No arbitrary shell tool enabled by default.
- Workspace-scoped file access.
- No cloud fallback in local-only mode.
- Explicit user approval for sensitive actions.
