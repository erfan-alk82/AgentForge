# ADR 0040: Export, import and retention

- **Status:** Accepted (issue #27, first part)
- **Date:** 2026-12-24

## Context

People need to take their data out, bring it back and stop it growing forever. `agentforge
backup` copies a whole SQLite file, secrets included, and does nothing for PostgreSQL.

## Decision

### Export and import

- One JSON document per project: its workflows, team roles, default workflow, chats and
  finished tasks with their timelines, plus the agents and skills, which all projects share.
  It is built through the storage contract, so SQLite and PostgreSQL behave the same, and it
  holds only fields named in the format. Credentials and accounts are not among them.
- Approval defaults are left out: an imported file must not decide what runs without asking.
  Imported tasks get the asking defaults and no device runner.
- History follows transcript visibility: an owner exports only the chats and tasks they can
  read.
- The file is untrusted. It is read up to 50 MB, validated against a schema with limits,
  checked for references, and its skills go through the security scan (ADR 0029). It is plain
  JSON, not an archive, so there are no paths to traverse and nothing to decompress.
- Every record gets a new id and is inserted in one transaction: all of it or nothing, and no
  existing row changes. A skill identical to an installed one is reused. Team roles and the
  default workflow are replaced only when asked.
- Owners only. Because agents and skills are shared, a file containing them needs an admin.
- It is built in memory. The size limit keeps that acceptable; there is no measured need for
  streaming or Rust.

### Retention

- Per project, three rules in days: task timelines, finished tasks, chats. All off by
  default. Saving shows what will be deleted first, applies at once, then hourly.
- Never deleted: running tasks, tasks with a checkpoint (resumable), the tasks those read as
  context, and tasks the tracker or a specification points at. A trimmed timeline keeps its
  closing event.
- `retention.TABLE_POLICY` names what happens to every table and a test keeps it complete.
  The append-only audit log is never deleted. Routing telemetry (ADR 0032) is kept
  too: it holds counts and costs, no text from the task.

## Not done yet

Scheduled backups and "delete everything".

## Consequences

- Restoring into another install leaves chats and tasks pointing at providers it doesn't
  have; new providers must be chosen.
- A failed team task keeps its checkpoint, so retention keeps it until it is resumed.
- Retention removes rows, not backups made earlier, and does not shrink the SQLite file.
