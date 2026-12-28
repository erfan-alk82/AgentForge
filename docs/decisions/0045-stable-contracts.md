# ADR 0045: Stable API, configuration and extension contracts

Status: accepted (#24)

## Context

Clients, scripts and runners depend on the API, on `AGENTFORGE_*` variables and on the optional
Rust extension. Nothing said which changes are safe.

## Decision

- The API stays under `/api/v1`. A trimmed OpenAPI snapshot of the last release is committed, and
  a test compares the code with it. Removals, newly required input and changed types fail;
  additions pass, so normal work needs no snapshot update.
- The environment variables in the configuration guide are the configuration contract; a test
  keeps the guide complete.
- `agentforge_core` carries an interface number. A mismatch falls back to Python.
- Removal needs a deprecation period (see `docs/guides/compatibility.md`).

## Consequences

A comparison written here, not a new dependency. It covers paths, parameters and JSON bodies; it
does not check event payloads or status codes of errors. Additions made after a release are only
protected once the snapshot is refreshed.
