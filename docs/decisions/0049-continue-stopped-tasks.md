# ADR 0049: Continue a failed or cancelled team task

- **Status:** Accepted
- **Date:** 2026-12-29
- **Extends:** [ADR 0013](0013-resume-team-runs.md)
- **Issue:** [#198](https://github.com/erfan-alk82/AgentForge/issues/198)

## Context

A team task that ran out of quota, had a wrong key or hit its step limit after three of four
agents had to start again. Its checkpoint was thrown away with the failure.

## Decision

- **Keep the checkpoint** when a team run fails or is cancelled. Only completion drops it.
- **Continue** uses the existing `POST /api/v1/runs/{id}/resume`, with an optional body:
  `provider_id`, `scope` (`all` or `failing`), `max_steps` (capped by the server's limit),
  `instruction`, `permissions` (same rule as a new task: only an owner may loosen them) and
  `accept_changes`. An empty body behaves as before.
- **One winner:** a single conditional `UPDATE` sets the run running, so two tabs cannot both
  continue it.
- **The folder:** when a run stops, the size and time of up to 5000 files are recorded. If they
  differ, continuing needs `accept_changes`. A larger folder, or a crash that left no record,
  is reported as not checked.
- **No silent repeat:** the agent that stopped starts its turn again and is told an earlier
  attempt may have left changes. Approvals are asked again.
- **Why it stopped:** `runs.error_code` (schema 25) holds the provider's code, `step_limit`,
  `budget_exceeded`, `check_failed`, `interrupted`, `cancelled` or `internal`.
- **Budgets:** what each provider used counts on against the per-task limits.
- **Retention:** runs interrupted by a restart are kept, as before. Failed and cancelled ones
  expire like other runs, together with their checkpoint.

## Not covered

- Single-agent tasks: [#199](https://github.com/erfan-alk82/AgentForge/issues/199).
- Tasks on a device runner: the server cannot check that folder, so they are refused.
