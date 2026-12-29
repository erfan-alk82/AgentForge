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

Not included: tracked tasks without a spec, handing an issue to the product owner, putting several
issues on the task board ordered by "blocked by", and listing the tasks of an issue on its page.
