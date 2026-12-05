# ADR 0005: SQLite for Initial Local Persistence

- **Status:** Accepted
- **Date:** 2026-12-05

## Context

The first release is single-user and local-first. It needs to persist configuration metadata, task runs, workflow checkpoints, approval records, and audit events without requiring a database server.

## Decision

Use SQLite for the initial implementation. Keep persistence behind repository interfaces so another database can be introduced later.

Store large artifacts and model files outside the SQLite database; persist paths or content-addressed references with appropriate access controls.

## Consequences

### Positive

- No separate database service.
- Easy backup and local development.
- Low operational overhead.

### Negative

- Write concurrency is limited compared with server databases.
- Multi-user remote deployments may require PostgreSQL or another server database.

## Revisit when

Concurrent workloads, multi-user access, or deployment requirements exceed SQLite's practical limits.
