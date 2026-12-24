---
paths:
  - "backend/agentforge/schema.py"
  - "backend/agentforge/migrations.py"
  - "backend/agentforge/db_upgrade.py"
  - "backend/agentforge/storage.py"
  - "backend/agentforge/storage_contract.py"
---

# Storage Rules

A schema change touches all of these together:

1. `schema.TABLES`, for new databases.
2. `schema.COLUMN_MIGRATIONS`, for a column added to an existing table.
3. `schema.DATA_TABLES` for a new table, and `IDENTITY_TABLES` if its id counts up by itself.
4. `migrations.MIGRATIONS`, with the next number, and `db_upgrade.SCHEMA_VERSION` set to it.

- Migrations are additive, forward-only and safe to run twice. Never edit or renumber one that is
  on `main`. Before you take a number, check the open pull requests: two branches must not use
  the same one.
- A new public storage method also goes into `storage_contract.StorageBackend`, with a case in
  `backend/tests/test_storage_contract.py`. It must work on SQLite and PostgreSQL.
- Rows that belong to a project are read and written only within that project.
- A stored value that an older version may still hold must stay readable.
