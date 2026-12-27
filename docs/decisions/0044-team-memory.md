# ADR 0044: Team memory shared across devices

- **Status:** Accepted (issue #94)
- **Date:** 2026-12-26

## Context

Memory (ADR 0011) is filed under a project and a folder path. Two people working on the
same project have different paths, so a decision one of them records never reaches the
other's agents, even with one database. projectmem keeps its log inside the checkout.

A shared decision steers other people's agents. That must be something a person chose.

## Decision

- An item gets two fields: `shared` and `author` (migration 22). A folder sees its own
  items and the shared items of its project. Links are seen elsewhere only when both ends
  are shared.
- **Only a person shares**, one item at a time, and only a confirmed one (`active` or
  `disputed`). Agent writes, task suggestions and pitfalls are never shared by themselves.
  Upgrading shares nothing.
- An agent that contradicts or replaces a shared item still waits for a person. Confirming
  the replacement retires the shared item only once the replacement is shared too.
- The search index stays in memory per project and folder. It is rebuilt when a stamp read
  from the database changes, so a server sees what another server wrote. The Rust engine
  is unchanged.
- Likely credentials are masked in every item before it is saved, and again when shared.
- **The projectmem log is shared by committing `.projectmem/` with the repository.** It is
  already a per-repository file, review and history come with git, and syncing it would
  mean AgentForge merging another tool's format. AgentForge masks what it records itself.

## Alternatives

- **Share everything in a project by default.** Simpler to use, but it would publish
  existing folder notes and unreviewed agent guesses to other people's agents.
- **Identify a repository by its remote URL** and share between its checkouts. Folders
  without a remote would be left out, forks and renames need rules, and it still needs a
  review step.

## Consequences

- Sharing is one more click for each item.
- Sharing is per project, not per repository: a project with several repositories shares an
  item with all of them.
- Devices share only through one database or one server. There is no sync between separate
  SQLite files.
- Any project member can edit, delete or stop sharing a shared item. The history records
  who did when people sign in.
- A folder that keeps a local replacement of a shared decision shows both until the
  replacement is shared.
- Masking recognises common shapes only.
