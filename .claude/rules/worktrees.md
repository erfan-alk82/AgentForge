---
paths:
  - "backend/agentforge/task_worktrees.py"
  - "backend/agentforge/agent/run_manager.py"
  - "backend/agentforge/acceptance.py"
---

# Task Worktree Notes

- A tracked task's run has two folders (ADR 0042). `run.workspace` is the workspace: memory,
  pitfalls and history go by it. The worktree is where the agents, checks and `SpecGate` work.
  Code that reads or writes the task's files must use the worktree, never `run.workspace`.
- Anything that restarts a run (resume, continuation) finds the worktree in the gate state saved
  in `run.started`.
- Never run `git worktree prune` or remove a folder outside `<data>/worktrees`: the user's own
  worktrees are registered in the same repository.
