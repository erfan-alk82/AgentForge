# ADR 0017: Projects and roles

- **Status:** Accepted (issue #70)
- **Date:** 2026-12-22

## Context

A shared server needs several people to work without seeing or changing each other's work.

## Decision

- A **project** owns its runs (and their approvals and events), chats, workflows, workspaces,
  memory, default permissions, default workspace and default workflow. Everything that existed
  before belongs to the project `default`.
- Each request works in one project: the `X-AgentForge-Project` header, else the
  `agentforge_project` cookie (event streams can't send headers), else the default project.
  Storage limits every read and write to it, so a new query in a route can't skip the rule.
  Outside a request (startup, the CLI) nothing is filtered. A run keeps the scope of whoever
  started it.
- **Roles:** `viewer` reads; `member` also runs tasks, decides approvals, chats and edits
  memory and workflows; `owner` also changes the project's permissions, members and
  workspaces. An **administrator** (`agentforge users add --admin`) also manages what all
  projects share (providers, agents, skills, MCP servers, packages, integrations), creates
  projects and chooses folders on the server.
- One function decides the role a request needs. A changing request it doesn't know about
  needs an administrator, so a new route is closed until someone opens it.
- A workspace belongs to one project and may not contain, or sit inside, another project's.
  A member starts runs only in the project's saved workspaces, and only an owner may give a
  task looser permissions than the project's defaults.
- Every changing request is recorded with who made it, the project, the path and the result,
  never the body: `GET /api/v1/audit`. Runs keep `created_by`, approvals `decided_by`.

In local mode the one local user is an administrator, so nothing changes for a single user.

## Limits

Projects separate people's data in AgentForge. They are not an operating-system sandbox: an
approved shell command runs on the server with the server's rights and can reach any file it
can. Give the member role only to people you would let run commands there. Deleting a project
is not offered yet.
