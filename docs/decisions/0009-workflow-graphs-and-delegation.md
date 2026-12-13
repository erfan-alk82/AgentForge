# ADR 0009: Workflow graphs and delegation (still without LangGraph)

- **Status:** Accepted
- **Date:** 2026-12-07
- **Supersedes in part:** [ADR 0008](0008-team-workflow-without-langgraph.md) (the fixed three-role line)

## Context

Users want more than one team layout: more agents per team, a described job for
each part, a visible order of who does what, several workflows to choose from,
and agents that know their teammates and can split work between them. ADR 0008
said to revisit LangGraph when workflows need branching.

## Decision

- A **workflow** is stored configuration: up to 8 nodes (an agent plus its job)
  and hand-off edges. It must be a directed acyclic graph; the API rejects
  loops, self-links, duplicates and unknown agents. Several workflows can exist;
  one is the default for team tasks.
- The runner is `GraphWorkflow` (`agent/graph.py`), plain Python:
  - Nodes run **one at a time** in topological order (stable by node order), so
    approvals never overlap and runs stay easy to follow. *Amended by
    [ADR 0012](0012-parallel-workflow-branches.md): independent branches now
    run at the same time.*
  - Each node gets the results of the nodes with an edge into it.
  - The node's agent role decides its turn: a **planner** writes a JSON plan
    that the next executor runs step by step; an **executor** does its job; a
    **reviewer** checks all work so far and may send it back once to the last
    executor.
  - Every agent's prompt lists the whole team in order with each job.
  - **Delegation** (per workflow, on by default): an agent may hand a subtask to
    an agent *downstream* of it with the `delegate_task` tool. Delegated agents
    cannot delegate again, and a run allows at most 6 delegations. Planners and
    reviewers stay read-only; every write or command still needs approval.
- The classic team is the simplest graph (`TeamWorkflow` = three nodes in a
  line, no delegation). The first workflow is created from the existing team.

## Why not LangGraph yet

The graph is small, acyclic and executed sequentially. A topological sort plus
role handlers is about 300 lines, fully tested with a scripted model, and adds
no dependency. LangGraph would pay off for parallel branches, durable
checkpoints across restarts, or human-in-the-loop interrupts beyond our
approval gate. Revisit when any of those is required.

## Consequences

- Branches that could run in parallel run one after another (slower, simpler).
- Delegation targets follow the flow direction, so no agent can bounce work
  back upstream and create a loop.
- Interrupted team runs are still not resumable after a restart.
