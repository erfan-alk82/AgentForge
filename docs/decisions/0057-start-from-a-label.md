# ADR 0057: Starting tasks from a label

- **Status:** Accepted
- **Date:** 2026-12-29
- **Issue:** [#207](https://github.com/erfan-alk82/AgentForge/issues/207), part of [#201](https://github.com/erfan-alk82/AgentForge/issues/201)

## Decision

- **Off by default, per repository**; only the project's owner turns it on, and the tasks run with
  that person's rights until they lose the role.
- **Polling every two minutes**, so nothing needs to reach the installation.
- **The label counts only from a person with write access**, looked up when the task starts.
- **The started task asks before it changes anything**, whatever the project's permissions, command
  rules, MCP tool modes or repository rules say. The mark is stored with the task, so it holds after
  continuing it and in every task that follows up on it.
  The issue text is untrusted, as in ADR 0053.
- **Each label event is written down before the task starts**, so it runs at most once, also
  after a restart. A daily limit per repository, and one task at a time.

## Consequences

AgentForge sets no labels and writes no comments here, so it cannot react to its own.

Not included: webhooks, conditional requests, adding to the task board instead of starting, a
money or token budget, the progress comment, milestones and Projects, and importing an epic.
