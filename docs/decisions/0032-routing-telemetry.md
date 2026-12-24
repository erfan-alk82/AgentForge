# ADR 0032: Routing telemetry

- **Status:** Accepted (issue #85)
- **Date:** 2026-12-24

## Decision

- When a run completes or fails, it stores one record per model tier and model it used: tokens,
  cost, attempts, pass or fail, whether the project's checks ran, and the kind of task.
- The kind comes from the same rules that route a planned task (ADR 0025). Other runs have none.
- An attempt is one try at passing on that model: each failed check, plus the one that passed. A
  move to a higher tier (ADR 0027) leaves its failed attempts, and a failure, on the lower tier.
- Cost uses the provider's known prices. When a price is unknown the cost is shown as unknown,
  never as zero.
- Monitoring shows **cost per completed task**: everything spent, including planners, reviewers
  and failed tasks, divided by completed tasks. This is not cost per merged change, because
  AgentForge does not know when a change is merged.
- The owner is shown a suggestion when a cheaper tier passed at least 80% of five or more
  checked tasks of a kind, or the default tier passed under half of them. Nothing applies it.
- Records belong to a project and every read is limited to the current one.

## Limits

- Cancelled and interrupted runs are not recorded, so their cost is missing here. The provider
  budgets still count it.
- A resumed run records only what it used after resuming.
- Suggestions read the 5000 newest records. There is no setting for a kind's default tier yet,
  so the owner acts by choosing a task's tier.
