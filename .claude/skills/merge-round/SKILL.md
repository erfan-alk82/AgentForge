---
name: merge-round
description: Prepare several open or stacked pull requests for merging in a safe order, and check that nothing was left behind afterwards. Use when many branches are open at once or one builds on another.
---

# Merge Round

The owner decides what is merged. Merge only when they ask for it.

## Before

1. List the open pull requests with their base, what they build on, CI state and conflicts.
2. Order them: foundations first, then what is stacked on them, then independent ones.
3. Look for clashes between branches, not only with `main`:
   - `git merge-tree --write-tree <a> <b>` shows conflicts without touching a checkout.
   - Two branches with the same migration number or ADR number merge without a conflict and are
     still wrong.
   - `CHANGELOG.md`, `run_manager.py`, `loop.py` and `Timeline.tsx` clash most often.
4. Changes to authentication, permissions, secrets, command execution or data deletion get an
   independent review first.

## During

- One at a time. After each merge, check the next branch against the new `main`; green CI from
  before the merge does not cover the combination.
- Resolve a conflict by merging `main` into the branch, keeping both intentions, and running its
  checks again. Do not force-push shared branches.
- Never delete a branch while an open pull request still has it as its base; change that base first.

## After

- Check that CI on `main` is green.
- Report loose ends: pull requests still open or closed without merging, branches with work that is
  not on `main`, issues that should have closed, and leftover worktrees.
- Remove a worktree only when it is clean and its branch is merged, and never with `--force`.
