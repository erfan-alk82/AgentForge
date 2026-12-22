# ADR 0018: Encrypted secrets and per-user API keys

- **Status:** Accepted (issue #71)
- **Date:** 2026-12-22

## Context

API keys, the GitHub token and MCP server environment values were plain text in the database.
With a shared database and several users that is not acceptable.

## Decision

- **AES-256-GCM** (the `cryptography` package, already installed with projectmem). Each value
  is bound to its row, so copying it elsewhere doesn't open it.
- **The master key is never in the database.** In order: `AGENTFORGE_SECRET_KEY`; an existing
  `<data dir>/secret.key`; the OS key store when the optional `keyring` package is installed;
  otherwise a new key file, protected with DPAPI on Windows and mode 0600 elsewhere.
- Encryption happens in the storage layer, so no service handles sealed text. Existing plain
  values are encrypted at the next start and the SQLite file is rewritten.
- **Per-user keys** (users mode): a provider belongs to whoever added it. Others see and use it
  only in projects the owner shares it with, and never change where the key is sent. Providers
  from before belong to the administrators until shared. Each user connects their own GitHub
  account. A resumed run uses the keys of whoever resumes it.

## What this protects, and what it doesn't

It protects database files, dumps and backups made from now on. It does not protect against
someone who can read both the database and the key, or who can run commands as the server's
user. **Backups made before the upgrade, including the automatic one in `backups/`, still hold the
secrets in plain text:** delete them, or
rotate the keys. PostgreSQL frees old row versions when it vacuums, not at once.

Keep a copy of the key apart from the database backups. Without it the secrets can't be read
and must be entered again. A DPAPI key file works only for the same Windows user on the same
computer: set `AGENTFORGE_SECRET_KEY` before moving data (also before
`migrate-to-postgres` to another machine).
