# ADR 0052: Repositories connected to a project

- **Status:** Accepted
- **Date:** 2026-12-29
- **Issue:** [#202](https://github.com/erfan-alk82/AgentForge/issues/202), part of [#201](https://github.com/erfan-alk82/AgentForge/issues/201)

## Context

GitHub was one token per person. Which repository a task worked in was guessed from the folder's
remote, and every repository had the same rules.

## Decision

- **A project lists its repositories**, several at once, each optionally linked to one of its
  workspaces. It is one project setting, so it is scoped, backed up, moved and erased like the
  other project settings; no new table. The token stays per person.
- **Rights are shown as GitHub reports them for the person looking.** Read access to issues, pull
  requests and checks is probed; write access to issues and pull requests can't be known without
  writing, so it is not claimed.
- **Settings:** a project default that a repository overrides field by field.
- **Actions** (read, comment, open issues, push, open pull requests) are off, ask or allowed, and
  are enforced in the loop, not in a prompt. Defaults: read is allowed, everything else asks.
  "Allowed" is the owner's explicit allowance and needs no approval; a task with GitHub switched
  off still has no GitHub tools.
- **`git_push` to a connected repository's base or default branch is refused**, whatever the
  settings say.
- **A repository that isn't connected behaves as before**, so existing projects need nothing.
- Changes live under `/api/v1/settings`, so they need the project owner and are audited.

## Consequences

- Connecting a repository makes comments, pushes, issues and pull requests ask even in a task whose
  permissions would not. That is deliberately the more careful direction.
- The push rule covers AgentForge's `git_push`. A `git push` typed into `run_command` is still
  governed by the command approval, not by these settings.
- Not included: a default agent, workflow or model tier per repository, per-repository test and
  lint commands, the repository's own pull request template, and a page per repository (settings
  open in a side panel).
