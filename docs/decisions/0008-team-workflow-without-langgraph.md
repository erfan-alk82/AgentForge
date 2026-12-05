# ADR 0008: Team workflow in plain Python (LangGraph deferred)

- **Status:** Accepted
- **Date:** 2026-12-05
- **Relates to:** [ADR 0001](0001-project-architecture.md), [Agents](../architecture/agents.md), [Workflows](../architecture/workflows.md)

## Context

The architecture docs propose LangGraph for multi-agent workflows. The first
multi-agent workflow is linear: plan → execute each step → review → at most one
revision → review. Project rules say to use LangGraph only where it adds clear
value and to keep dependencies minimal.

## Decision

- Implement the workflow as `TeamWorkflow` (`agent/team.py`): a deterministic
  Python supervisor that runs role-specific `AgentLoop`s.
- Roles: **planner** (read-only tools, outputs a JSON plan of 1–8 steps),
  **executor** (all tools; writes and commands still need user approval),
  **reviewer** (read-only tools, outputs a JSON verdict and issues).
- Every structured output is validated with Pydantic. An unusable plan falls
  back to a single step (the goal); an unusable review counts as approval with
  the raw text as its summary. Neither failure stops the run.
- Limits: 8 plan steps, `AGENTFORGE_MAX_AGENT_STEPS` model turns per agent,
  1 revision round. Token usage is metered across all agents.
- Events carry an `agent` tag plus `plan.*`, `review.completed` and
  `agent.started/finished`, so the UI can show who did what.
- Users choose per run: `mode: "single"` (default) or `"team"`.

## Consequences

- No new dependency; the workflow is easy to test with a scripted model.
- Checkpointing/resume of a half-finished team run is not supported yet; an
  interrupted run is marked failed, as for single-agent runs.
- Revisit LangGraph when workflows need branching, parallel agents, or
  durable checkpoints across restarts.
