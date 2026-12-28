# ADR 0047: Deploy hooks and rollback

Status: accepted (#92)

## Decision

- A project's owner may set a deploy command, a rollback command and a webhook. Off by default.
  They are kept as an encrypted setting.
- Each deployment is a record with a snapshot and a digest of the command and webhook. Approval
  is for that record; if the configuration changed, it is refused.
- Running without approval needs the owner's explicit `auto` setting. A rollback is always
  approved by a person.
- Merges are detected by the watcher of ADR 0043, including ones made by hand, for a day.

## Consequences

The command is not sandboxed. A rollback is only as good as the project's rollback command. A
merge made more than a day after publishing is not seen.
