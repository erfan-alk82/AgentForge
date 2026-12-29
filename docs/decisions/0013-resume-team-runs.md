# ADR 0013: Resume team runs after a restart

- **Status:** Accepted; extended by [ADR 0049](0049-continue-stopped-tasks.md)
- **Date:** 2026-12-13
- **Builds on:** [ADR 0005](0005-local-first-storage.md), [ADR 0009](0009-workflow-graphs-and-delegation.md), [ADR 0012](0012-parallel-workflow-branches.md)
- **Issue:** [#9](https://github.com/erfan-alk82/AgentForge/issues/9)

## Context

A restart (a new version, `docker compose up --build`, a crash) used to fail every
running task. Team tasks can take many model calls; losing a finished plan and
half the steps wastes time and tokens.

## Decision

- **Checkpoint:** a `run_checkpoints` row per team run in SQLite.
  - `setup`: written at start; holds what the run record doesn't (the agents'
    shared context, delegation on/off).
  - `state`: written after every finished node and every finished plan step;
    holds outputs per node, results, plans waiting for their executor, finished
    steps of a plan in progress, the review, and delegation counts.
  - Small JSON writes, I/O-bound: no Rust (see ADR 0003).
- **Shutdown:** a graceful stop no longer cancels runs. It emits
  `run.interrupted` and leaves them active. A crash leaves them active too.
- **Next start:** every active run is marked *failed* with
  "Interrupted by server restart." and gets a `run.failed` event, so open
  pages stop waiting. Approvals that were pending are marked *expired*.
- **Resume:** `POST /api/v1/runs/{id}/resume`, and **Resume** on the task page.
  - Only team runs that were interrupted can resume: a run that finished drops
    its checkpoint, so a failed run with a checkpoint was interrupted.
  - The agents come back from the run's snapshots (same agents, models, jobs
    and hand-offs). The run keeps its id, events and token count, and gets
    `run.resumed` with the nodes it kept.
  - Finished nodes and plan steps are not run again. The node (or plan step)
    that was working starts its turn again, so an approval it was waiting for is
    **asked again**, with the usual diff and checks. A write it had already made
    stays in the workspace and the agent sees the file as it is.
- Single-agent tasks are not checkpointed: they are one turn, and *Continue
  this task* already builds on a finished run.

## Consequences

- A restart costs at most the turn that was running, not the whole task.
- The event stream may now hold `run.failed` and then more events, so it
  replays the whole history and ends only when the run is over.
- A checkpoint is replaced on every save; old states are not kept.
- If an agent or provider used by the run was deleted, resume refuses with a
  clear error; the user can run the task again instead.
