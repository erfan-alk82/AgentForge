# ADR 0019: A server with device runners

- **Status:** Accepted (issue #72)
- **Date:** 2026-12-22

## Context

Several devices should work on one project. Giving each device the database would give each
one every key and record; giving the server every device's files is not possible.

## Decision

- **The server** keeps models, keys, permissions, approvals and history, and calls the models.
- **A runner** (`agentforge runner`) holds a folder on a person's own computer and carries out
  only the file and command tools of tasks **that person** starts. It has no database access
  and no model keys.
- The runner signs in once, registers, gets a token for itself and signs out. It asks for work
  over HTTP (long poll), so the device needs no open port. The registry is in memory: after a
  server restart, start the runner again.
- On a runner every change and command asks, whatever the project's permissions say, and only
  the runner's owner can approve. The device confines paths to its folder, and
  `--no-commands` refuses the shell whatever the server asks.
- Plain `http` to another host is refused unless `--insecure` is given.

## Limits

- The runner trusts its server: an approved command runs with the rights of the person who
  started the runner. Connect only to a server you trust.
- The task's workspace on the server still supplies memory and project context, so keep it and
  the device's checkout on the same repository. File uploads and MCP tools are not available
  on runner tasks, and an interrupted one is started again rather than resumed.
- A runner that disconnects fails the tool calls waiting for it.
