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

## Added later

- **One commit per step** is a choice at finish time. While a task about an issue runs, the files
  after each plan step are kept as a git tree; no commit and no ref is made until confirmed.
  Trees made on another commit, or cleaned away by git, are left out.
- **Saying work started** (comment, assignee, label) is something a person does from the issue,
  each part off by default, previewed, and refused when the repository turns that action off.
  Comments need `comment`; assignee and label need `open_issues`.
- **The state** of the pull request is read from GitHub when shown; nothing is stored.
- **Cleanup** needs a merged pull request and a local branch that is exactly the merged commit,
  with nothing uncommitted. The branch on GitHub is not deleted.

Not included: tracked tasks with a specification keep their own pull request step.
