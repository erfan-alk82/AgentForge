# ADR 0027: Escalation on failed verification

- **Status:** Accepted (issue #84)
- **Date:** 2026-12-24

## Decision

- An agent on a model tier (ADR 0024) that fails the project's checks (ADR 0026) gets the
  failure back once on the same model. The second failure moves it to the next tier up that
  has a different model, with the failure output, in the same conversation.
- Only the verification gate triggers this, never the agent's own account of its work. A check
  the user refused to run does not count, since it says nothing about the work.
- Each tier gets two failed checks before the next one. On the highest tier reachable, the
  agent gets the failure back twice, as before, and then the task fails.
- A tier is skipped when its model was already tried, when its daily budget is used up, or
  when no connected model meets it.
- Nothing is above `local`. An agent that requires `local_only`, or is set to the `local` tier,
  only moves to local models. The fallbacks of work on the `local` tier are limited to local
  models too.
- An agent on the `default` tier has no ladder and behaves as before.
- Only the model changes: tools, approvals, permissions, the publish guard, the runner device
  and the run's spend stay as they were. Per-run budgets count each provider's use in the run.
- The agent keeps the higher tier for the rest of its work in that run.
- The timeline shows each retry (`escalation.retry`) and each move (`model.escalated`) with the
  check that failed.

## Limits

- The agent's step limit still applies, so a long task may reach it before the top of the ladder.
- The run record lists the models it started with; later models are in the timeline.
- A run resumed after a restart starts again on the tier it was given.
