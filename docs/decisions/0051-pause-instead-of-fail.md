# ADR 0051: Pause a task instead of failing it

- **Status:** Accepted
- **Date:** 2026-12-29
- **Extends:** [ADR 0049](0049-continue-stopped-tasks.md), [ADR 0050](0050-checkpoints-inside-a-turn.md)
- **Issue:** [#200](https://github.com/erfan-alk82/AgentForge/issues/200)

## Context

A used-up quota or a wrong key ended the task although nothing was wrong with the work.

## Decision

- **A field, not a new status** ([ADR 0045](0045-stable-contracts.md)): a paused run keeps
  `status: "failed"` and gets `paused: {reason, at, until}`. Older clients show a failed task,
  which they can still continue. `runs.paused` is schema 27.
- **Causes:** quota, rate limit, sign-in, billing, timeout, unreachable, open circuit, a
  retryable HTTP error, budget, step limit, or a person. Everything else only fails. A pause
  happens after the existing retries and fallbacks.
- **No worker is held;** a paused run survives restarts and is not removed by retention.
- **Choices:** continue (ADR 0049, with another model or limit) or stop (`cancel`).
- **By hand:** `POST /api/v1/runs/{id}/pause` takes effect before the agent's next step.
  Branches running in parallel stop too; their open calls count as unknown (ADR 0050).
- **Project setting** (`/api/v1/settings/pause`, owners): pausing is on; continuing by itself is
  **off**. Turned on, it covers only quota, rate limit, timeout, unreachable, open circuit and
  outage, waits for the provider's reset time or a doubling delay, and stops after
  `max_attempts` or `max_hours`. It runs as the person who started the task, with their current
  role, and budgets apply as usual. It does not accept a changed folder.
- **Unattended runs** send `"pause": false`.
