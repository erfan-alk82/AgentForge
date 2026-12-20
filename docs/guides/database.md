# Database

AgentForge stores providers, agents, workflows, tasks, chats and memory in one database.

| Backend | For | Needs |
| --- | --- | --- |
| **SQLite** (default) | One person on one machine | Nothing. A single file, `agentforge.db`, in the data folder. |
| **PostgreSQL** | A team, or several devices sharing one database | A PostgreSQL 14+ server and the `psycopg` package. |

Both run the same code and the same tests. The choice is explained in
[ADR 0015](../decisions/0015-storage-interface.md).

## Install the PostgreSQL driver

PostgreSQL support is optional, so the driver is not installed by default and is not in
`uv.lock`:

```powershell
pip install "psycopg[binary,pool]>=3.2,<4"
```

Docker image: build with `AGENTFORGE_WITH_POSTGRES=1`, for example
`AGENTFORGE_WITH_POSTGRES=1 docker compose build`. To also start a PostgreSQL container, set
`AGENTFORGE_DB_PASSWORD` in `.env` and run `docker compose --profile postgres up -d`. The
database is not published to the host.

## Schema versions and upgrades

The schema changes through numbered migrations (`backend/agentforge/migrations.py`).

- Each migration runs once, in order, and is recorded in the `schema_migrations` table.
- Migrations only move forward. To go back, restore a backup.
- Opening a database that has a migration this AgentForge doesn't know is refused, so an old
  version never writes to a newer schema.
- A fresh database and an upgraded one end with the same tables and columns. A test checks it
  on both backends.
- SQLite: the file is backed up to `backups/` before an upgrade (see `agentforge backup`).
  PostgreSQL: back up with `pg_dump` before upgrading AgentForge.
- When several AgentForge processes start at once against PostgreSQL, they take turns: one
  applies the migrations while the others wait.

## Running the tests against PostgreSQL

The storage tests run on SQLite always, and on PostgreSQL when a test database is given. They
create a schema of their own for each test and drop it afterwards, so use a database you don't
mind them writing to:

```powershell
$env:AGENTFORGE_TEST_DATABASE_URL = "postgresql://agentforge:agentforge@localhost:5432/agentforge_test"
uv run --with "psycopg[binary,pool]>=3.2,<4" pytest tests/test_storage_contract.py tests/test_migrations.py
```

## Writing SQL for both databases

All SQL is in `storage.py` and `schema.py`. Stay inside what both accept:

- `?` placeholders (translated for PostgreSQL), never string formatting for values.
- `INSERT ... ON CONFLICT (key) DO UPDATE` (use `database.upsert`), not `INSERT OR REPLACE`.
  Name the existing row in `DO UPDATE` (`provider_usage.requests + 1`); PostgreSQL rejects bare
  column names there.
- `CASE WHEN ... THEN 1 ELSE 0 END` instead of summing a comparison.
- Every selected column in `GROUP BY` or an aggregate.
- Booleans as `0`/`1` integers, timestamps as ISO text, JSON as text.
- Anything that can't be shared goes in a small named fragment in `storage.py`.
