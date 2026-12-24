# Workflow Architecture

A workflow defines which agents work on a team task and who hands off to whom. The
orchestration is plain Python (`backend/agentforge/agent/graph.py`), not LangGraph
([ADR 0008](../decisions/0008-team-workflow-without-langgraph.md)).

## Model

- A directed graph without loops, of up to 8 steps. Each step has an agent and a job.
- A connection from A to B means B starts after A and receives its result.
- Steps whose inputs are done run at the same time, up to `AGENTFORGE_MAX_PARALLEL_AGENTS`
  ([ADR 0012](../decisions/0012-parallel-workflow-branches.md)).
- A planner writes a plan, an executor does the work, and a reviewer checks it and can send
  it back once. Planners and reviewers are read-only.
- With delegation on, an agent can hand a bounded number of subtasks to agents later in the
  flow ([ADR 0009](../decisions/0009-workflow-graphs-and-delegation.md)).

## Reliability and control

- Each agent has a turn limit.
- A checkpoint is saved after every finished step and plan step, so a run interrupted by a
  restart can be resumed ([ADR 0013](../decisions/0013-resume-team-runs.md)).
- Approval is enforced by the application, not by a prompt: the run waits until someone
  decides ([approvals](../guides/approvals.md)).
- A project can require its test and lint commands to pass
  ([ADR 0026](../decisions/0026-verification-gate.md)); agents on a model tier can move up
  one after verified failures
  ([ADR 0027](../decisions/0027-escalation-on-failed-verification.md)).
