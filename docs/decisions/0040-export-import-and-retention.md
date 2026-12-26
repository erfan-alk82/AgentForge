# ADR 0040: Export, import, retention, backups and erasing

- **Status:** Accepted (issue #27)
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

### Scheduled backups

- Off by default. An admin sets how often and how many to keep, or backs up at once. The last
  result and the last success are shown.
- SQLite only, with the online copy upgrades already use, in a worker thread. It is written
  beside its final name and renamed, so no half-written file looks like a backup.
- Only files named `scheduled-<time>.db` are removed. Upgrade and command line backups, and
  anything else in the folder, stay.
- PostgreSQL: AgentForge does not run or ship `pg_dump`, whose version and credentials are the
  operator's business. The UI and guide say so.
- A backup holds secrets sealed with the encryption key, which is not in it.

### Delete everything

- Two scopes. A project, by its owner: its tasks, chats, workflows, memory, specifications,
  tracker, workspace entries and settings; the project and its members stay, with default
  settings. The installation, by an admin: also providers and keys, agents, skills, MCP
  servers, other projects and all settings.
- Accounts and sessions always stay, so nobody is locked out. So does the audit log: it is
  append-only, and the erase is itself an entry in it.
- Counts are shown first. The server checks the typed project name, or `AgentForge` for the
  installation, and refuses while tasks run. One transaction: all or nothing.
- Folders, repositories, device runners and backups are never touched.
- `erase_plan.py` names every table for both scopes and a test keeps it complete.
- On SQLite deleted rows are overwritten (`secure_delete`). This is not forensic erasure.

## Consequences

- Restoring into another install leaves chats and tasks pointing at providers it doesn't
  have; new providers must be chosen.
- A failed team task keeps its checkpoint, so retention keeps it until it is resumed.
- Retention and erasing remove rows, not backups made earlier, and do not shrink the SQLite
  file.
- Erasing the installation also turns the backup schedule off.
