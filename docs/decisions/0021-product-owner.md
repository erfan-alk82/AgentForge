# ADR 0021: A product owner per project

- **Status:** Accepted (issue #74)
- **Date:** 2026-12-22

## Context

Team mode has a planner, an executor and a reviewer. Nobody owns a project from the business
need to acceptance.

## Decision

- A project may name one agent as its product owner, with project instructions, a model tier
  and how much it asks.
- Every task of that project then runs as product owner (intake, spec, plan) → the task's
  workers → product owner (final acceptance, which can send work back). A single-agent task
  becomes such a team; a workflow gets one step before its first agents and one after its last.
  In a team task the chosen planner and reviewer are replaced.
- It reuses the graph engine: no new orchestration and no dependency.
- The product owner gets no tool that changes anything, whatever the agent has configured.
  The "ask before every change" level tightens the task's approvals; no level loosens them.
- Model tiers map to the existing model requirements (local only, at most $1 per million input
  tokens, or 128k context with tool use). A provider qualifies only if its capabilities say so.

## Limits

- There is no question dialog in the middle of a task. "Raise questions" tells the product
  owner to put them in the result, and the owner answers with a follow-up task.
- Chats are not tasks and don't go through it.
- "Prototype" is a step the product owner plans, not a separate stage.
