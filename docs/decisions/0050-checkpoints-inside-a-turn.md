# ADR 0050: Save an agent's conversation inside its turn

- **Status:** Accepted
- **Date:** 2026-12-29
- **Extends:** [ADR 0049](0049-continue-stopped-tasks.md)
- **Issue:** [#199](https://github.com/erfan-alk82/AgentForge/issues/199)

## Context

A checkpoint was written between agents, so a single-agent task could not continue, and a team
task repeated the whole turn of the agent that stopped.

## Decision

- **Table `run_turns`** (schema 26): the newest conversation per workflow node, without the
  system prompt. Written before an agent's tool calls run and after each result. Dropped when the
  turn finishes, when the task completes, and with the task (erase, retention).
- **Provider-neutral messages**, so another provider can take over; the existing compaction fits
  them into a smaller context.
- **Unknown outcomes:** a call saved without a result is answered "unknown: it may or may not
  have happened". If the agent makes the same call again, it asks for approval even when the
  task's permissions would allow it. A command that was still waiting for approval is treated
  the same way: the agent asks again and the person decides again.
- **Size:** past 2,000,000 characters the oldest tool output is cut from the saved copy.
- **Visibility:** no API returns saved turns, and they are not in data exports.
- **Not saved:** delegated subtasks (part of the caller's turn) and external workers.

## Cost

Saving took about 6 ms for 40 KB, 8 ms for 200 KB and 13 ms for 800 KB on SQLite on the
development machine, small next to a model call.
