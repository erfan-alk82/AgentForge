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

## Default posture

- Localhost-only API.
- No arbitrary shell tool enabled by default.
- Workspace-scoped file access.
- No cloud fallback in local-only mode.
- Explicit user approval for sensitive actions.
