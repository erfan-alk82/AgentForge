# ADR 0015: A storage contract with SQLite and PostgreSQL backends

- **Status:** Accepted (issue #63)
- **Date:** 2026-12-20
- **Builds on:** [ADR 0005](0005-local-first-storage.md), [ADR 0011](0011-memory-graph.md)

## Context

All persistence went through one `Storage` class over a single `sqlite3` connection behind a
lock. The memory graph ran its own SQL on the same connection, and upgrades were `PRAGMA
user_version` plus `ALTER TABLE ADD COLUMN`. ADR 0005 promised that another database could be
introduced later. Teams that work from several devices now need one central database, local or
hosted, while a single-user install must still need no extra service.

## Decision

**1. A contract, not a class.** `agentforge/storage_contract.py` defines `StorageBackend`, a
`Protocol` listing every operation services use. Services and the memory engine depend on it.
`SqlStorage` implements it once, in SQL both databases accept, over a `Database` adapter
(`SqliteDatabase`, `PostgresDatabase`). `SqliteStorage` (the former `Storage`, which stays as an
alias) and `PostgresStorage` are the two ready-made combinations.
`tests/test_storage_contract.py` runs the same behaviour tests against every backend, and fails
when a public method is missing from the contract or from an implementation.

**2. Data layer: plain SQL behind a small `Database` adapter, no ORM.**

- SQLite uses the standard library. PostgreSQL uses `psycopg` 3 with `psycopg_pool`, an
  optional dependency installed only when a PostgreSQL URL is configured.
- The SQL stays in one place and is written in the subset both databases accept: `?`
  placeholders (translated for PostgreSQL), `ON CONFLICT` upserts instead of `INSERT OR REPLACE`,
  `CASE` instead of boolean arithmetic, text ISO timestamps, JSON in `TEXT`, booleans as
  `INTEGER`. Where a statement cannot be shared, the adapter exposes a named dialect fragment.
- Schema changes are versioned, forward-only migrations (SQL per dialect), recorded in a
  `schema_migrations` table. See issue #64.

**3. Async without a global lock.** Every contract method is a coroutine. Blocking driver calls
run in worker threads. The SQLite adapter keeps one connection and a lock (SQLite allows one
writer anyway). The PostgreSQL adapter uses a connection pool, so independent requests overlap.

**4. SQLite stays the default.** With no database URL set, AgentForge uses the embedded file
exactly as before. PostgreSQL is the backend for shared use.

## Alternatives considered

- **SQLAlchemy Core or ORM with Alembic.** Solid, but the schema is 19 tables and about 65
  operations of simple SQL. SQLAlchemy's async engine needs a different driver per database
  (`aiosqlite`, `asyncpg`), and Alembic's main value, autogenerating migrations from ORM models,
  does not apply without models. It adds three dependencies and a rewrite of every query for
  little gain. Revisit if the schema grows past what hand-written SQL stays readable for.
- **Prisma.** Not an option: it targets Node and TypeScript, and its Python client is archived.
- **Two separate implementations of every query.** Doubles the code and lets the backends
  drift. Rejected in favour of one SQL body with a thin dialect layer.

## Consequences

- Services can no longer reach for the connection; the memory store moves behind the contract
  (issue #66).
- A backend is added by implementing the contract and passing the shared tests.
- PostgreSQL support costs one optional dependency. Because it is optional, it is not in
  `uv.lock`; it is installed on demand (documented with the PostgreSQL backend, issue #64).
- Dialect differences are limited to a few named fragments (duration arithmetic, message
  ordering) and the DDL, all covered by the shared tests running on both databases in CI
  (issue #68).

## Rollout

| Step | Issue |
| --- | --- |
| Contract and this ADR | #63 |
| PostgreSQL backend, versioned migrations | #64 |
| `AGENTFORGE_DATABASE_URL`, startup validation, doctor check | #65 |
| Memory tables behind the contract | #66 |
| SQLite to PostgreSQL copy tool | #67 |
| CI runs both databases | #68 |
