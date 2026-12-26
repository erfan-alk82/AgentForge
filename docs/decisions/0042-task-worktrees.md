# ADR 0042: A git worktree per task, one writer per file

- **Status:** Accepted (issue #86)
- **Date:** 2026-12-26

## Context

Tracked tasks (ADR 0023) all worked in the spec's workspace folder, so two running at once saw
and could overwrite each other's uncommitted changes.

## Decision

- A tracked task whose workspace is a git repository with a commit works in its own worktree,
  `<data>/worktrees/<name>`, on the branch its pull request uses (ADR 0037). With one pull
  request per spec, the spec's tasks share one branch and worktree and run one at a time.
- The run still belongs to the workspace: memory, history and continuation go by it. Agents'
  file tools, commands, checks, the spec gate and its evidence use the worktree.
- A new worktree starts from the workspace's `HEAD`, plus the branches of the done tasks it
  depends on and of the spec's acceptance-test task. If one doesn't merge, the task doesn't
  start.
- When a run completes, AgentForge commits what is left on the task's branch, so later tasks and
  the owner can see it. It never merges or pushes by itself. A failed run is left uncommitted
  and the next attempt continues from it.
- The plan's files are stored on the task. A task doesn't start while a running task of the same
  repository declares an overlapping file or folder. No files, or a pattern, overlaps
  everything.
- A finished task's worktree and branch are removed, when the next task starts, once the
  branch adds nothing to the workspace's `HEAD` (merged, including by squash). The owner can
  also remove one from the task board. Without the owner's explicit OK nothing is removed that
  has uncommitted changes or commits that are neither merged nor pushed, and a pushed but
  unmerged branch is kept. Only worktrees under `<data>/worktrees` are ever touched.

Folders that are not git repositories (or not committed in one), tasks on device runners and
runs that are not tracked tasks work as before.

## Limits

- **Finished work is on a branch, not in your folder,** until you merge it.
- A worktree has only committed files. Uncommitted changes, and ignored files such as `.env`,
  `node_modules` or a virtual environment, are not there, so a project's checks may need to set
  up what they use.
- The declared files decide what waits; writes are not restricted to them. A stray edit shows up
  as a merge conflict.
- Overlap is checked when a task starts, within one server. It doesn't cover continuing an
  earlier run, or runs that are not tracked tasks.
- Ignored files in a worktree are not treated as work and go with it. So does project memory
  that projectmem wrote there.
- A worktree is a separate folder, not a sandbox (ADR 0039): a shell command can still reach the
  workspace and the repository's shared git data.
