# ADR 0053: From a GitHub issue to a task

- **Status:** Accepted
- **Date:** 2026-12-29
- **Extends:** [ADR 0052](0052-connected-repositories.md)
- **Issue:** [#204](https://github.com/erfan-alk82/AgentForge/issues/204), part of [#201](https://github.com/erfan-alk82/AgentForge/issues/201)

## Decision

- **Only connected repositories** can be browsed or attached.
- **The server fetches the issue.** A run names issues (`issues` on `POST /api/v1/runs`); the text
  is never pasted into the task by the person or the browser.
- **The text is untrusted.** It is a bounded, labelled block of task context with authors, saying
  what was left out. Images and attached files are named, not fetched. Permissions, approvals and
  budgets are enforced in code, so nothing in it can change them.
- **A copy is kept** per run (a setting, erased with the project) so a later change can be shown.
- **The mark is inherited.** A task that continues one, or takes it as context, is held to the
  same, over any number of follow-ups. It is stored apart from the checkpoint (`run_marks`).
- **Private text does not leave by itself.** A task given a private repository's issue asks before
  any GitHub action other than reading in a repository that is not known to be private, whatever
  its settings allow, and no memory is suggested from it.

## Consequences

The approval guard covers the GitHub tools. It cannot recognise private text in a `run_command`
that publishes, or in memory an agent writes itself; both still follow their own approval rules.

## Added later: two ways to work

- **A tracked task may have no specification** (`spec_id` empty), made only from an issue. Its
  folder, provider and issue are a setting per task, erased with the project; no new column.
  A task with a specification is unchanged: it still needs it approved.
- Such a task is published with the run's finish step (ADR 0054), from its own branch; the
  specification's pull request preview refuses it.
- **Planning** creates a specification from the same bounded issue text. Its tasks and prototype
  inherit the private mark.
- **The size suggestion** is a few counts (length, checkboxes, comments, an `epic` label), shown
  as advice.
- **The board** orders by GitHub's "blocked by" links and by the same words in the text. Asking
  twice adds nothing twice.
