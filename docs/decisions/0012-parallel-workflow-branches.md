# ADR 0012: Parallel workflow branches

- **Status:** Accepted
- **Date:** 2026-12-13
- **Amends:** [ADR 0009](0009-workflow-graphs-and-delegation.md)
- **Issue:** [#10](https://github.com/erfan-alk82/AgentForge/issues/10)

## Context

ADR 0009 runs workflow nodes one at a time so approvals never overlap. In a
workflow such as *API → (Frontend, Docs) → Reviewer*, Frontend and Docs do not
depend on each other, yet Docs waits for all of Frontend. Most of a node's time
is spent waiting on the model, so running independent branches at the same time
shortens a task by about the number of branches.

## Decision

- `GraphWorkflow` starts a node as soon as every node with an edge into it has
  finished. Ready nodes start in flow order, at most
  `AGENTFORGE_MAX_PARALLEL_AGENTS` at once (default 3; `1` restores the old
  one-at-a-time order). Plain `asyncio` tasks; still no LangGraph.
- A join (a node with several inputs) waits for all of them and gets every
  hand-off.
- If one branch fails or the task is cancelled, the other running branches are
  cancelled, and the run ends as before.
- **Approvals:** branches can wait on approvals at the same time. Each request
  is queued on its own (the task page and the approvals inbox list all of them),
  and `approval.requested`, `tool.call` and step events name the asking agent
  (`agent_name`, e.g. "Coder 2"), so two agents with the same role are told
  apart. The run stays *awaiting approval* until no request is open.
- **Roles with several branches:**
  - A planner's plan goes to its first executor downstream (falling back to the
    next executor in the flow), not to whichever executor happens to start next.
  - A reviewer sends work back to the last executor before it in the flow.
- Safety does not change: every write or command still needs its own approval;
  workspace writes from parallel branches go through the same checks.

## Consequences

- Faster multi-branch workflows; no new dependency.
- The timeline interleaves agents, so tool rows show the agent's name.
- Two branches may edit the same file. Approvals show each change with its diff,
  and the user decides; workflows that need a strict order should use an edge.
- Resuming a run after a restart (issue #9) must save which nodes have finished,
  not a single position in the order.
