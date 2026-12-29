# ADR 0054: From a finished issue task to a pull request

- **Status:** Accepted
- **Date:** 2026-12-29
- **Extends:** [ADR 0053](0053-issues-to-tasks.md)
- **Issue:** [#205](https://github.com/erfan-alk82/AgentForge/issues/205), part of [#201](https://github.com/erfan-alk82/AgentForge/issues/201)

## Decision

- **A person finishes the task**: one preview of the commit, the branch, the pull request and an
  optional comment; a click sends exactly that. Its digest includes the tree that would be
  committed, so a change after reading asks again.
- **The closing line is written by AgentForge** from the stored link (`Closes #n` or `Refs #n`).
  Model, issue and person text has issue references and mentions broken up.
- **Every step looks first**: nothing new means no commit, an open pull request for the branch is
  reused, and a comment carries a hidden marker. A retry after a lost reply duplicates nothing.
- **No force-push**, and never onto the base or default branch.
- Repository rules apply: draft, labels, reviewers, assignees, branch pattern, commit style; an
  action switched off is refused.
- **Commit only** is the same preview without pushing.

## Consequences

The commit takes every change in the task's folder, which the preview lists.

Not included: one commit per step, the repository's pull request template, assigning yourself or
labelling the issue, commenting when work starts, the state of checks, review and merge on the
task and the issue, cleanup after the merge, and tracked tasks (they keep their own pull request
step).
