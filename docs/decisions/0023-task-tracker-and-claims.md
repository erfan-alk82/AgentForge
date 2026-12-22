# ADR 0023: Project task tracker

- **Status:** Accepted (issue #79)
- **Date:** 2026-12-22

## Decision

- Tasks are database rows of a project: status, dependencies, spec, and who they are for
  (agent, model tier, runner) with links to the run and pull request.
- Approving a spec creates tasks from its plan. Re-approving replaces the ones not started.
  Tasks can also be added by hand, depending only on tasks that already exist, so there are no
  cycles.
- **Ready** means not started, every dependency done, and the spec approved. Only ready tasks
  can be started.
- Status follows the run: completed makes the task done; failed or cancelled makes it
  available again. It is caught up whenever tasks are read, so no background job is needed.
- The model tier and pull request link are recorded for people; they don't change how a task
  runs.
