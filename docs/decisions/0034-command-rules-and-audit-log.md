# ADR 0034: Command rules and the audit log

- **Status:** Accepted (issue #17)
- **Date:** 2026-12-24

## Context

Approval settings say how cautious a task is, but a project can't say "never this command" or
"this one is fine", and nothing keeps a lasting account of what agents did. ADR 0017 already has
an `audit_log` table for API requests.

## Decision

### Audit log

- Agent actions go into the same `audit_log` table, with the task, agent, action, redacted
  detail, decision, approver, outcome and duration. API request entries leave these empty.
- An action is anything that changes something: file changes, commands, GitHub and MCP tools,
  including refused, rejected and cancelled ones, the project's own checks and actions carried
  out on device runners. Reading is not recorded.
- The detail is the command or the file path, never file contents or output. Known token shapes
  and values named like secrets are redacted before storing.
- Append-only: there is no API or storage method that edits or deletes an entry.
- Project owners read it (Monitoring) and export it as CSV or JSON, newest 10 000 entries.
  CSV cells that a spreadsheet could read as a formula are prefixed with `'`.

### Command rules

- A rule is allow or deny, a command pattern, an optional folder pattern and an optional
  "uses the network" condition. Only `*` is special, matched without regular expressions, so a
  pattern cannot stall the server. A project has at most 100. Owners change them in Settings.
- **Deny wins** and refuses the command in every approval mode, without asking.
- **Allow** only spares the question, on commands **Auto**, for a command that ADR 0030's
  analysis read completely and that stays inside the workspace. It never applies to destructive
  patterns, git, shells, inline code or protected folders, and it keeps the file-change and
  GitHub settings and recorded decisions. Every command of a line that needs a person must be
  covered.

## Limits

- **This is not a sandbox** (#19). Rules read the command line: a script or another spelling can
  do what a deny rule names. Network detection is a guess from the program and its arguments.
- Redaction works by pattern and can miss a secret. Task timelines keep the original arguments.
- The log is append-only through AgentForge, not tamper-proof: whoever can write the database
  can change it.
- An entry is written when the action ends, so one interrupted by a crash is missing.
- projectmem's own automatic notes after a review are not in this log.
- Entries have the task's starter by name; API request entries also carry a user id.
