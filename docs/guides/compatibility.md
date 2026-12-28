# Compatibility and deprecation

What you can rely on between releases, and how it changes.

## What is stable

| Contract | Where it is defined |
| --- | --- |
| HTTP API under `/api/v1` | `docs/api/openapi-v1.json`, the last released API |
| Run events | Readers skip unknown types and fields; old runs keep opening |
| Environment variables | [Configuration](configuration.md) |
| Command names and exit statuses | [Command line](cli.md) |
| Database | Migrations only add; a newer database is refused, never altered |
| Rust extension | `agentforge/native.py` (`API_VERSION`); the Python engines remain |

Not covered: the web interface, Python modules (there is no library API), prompts and log text.

## What may change at any time

New endpoints, new optional request fields, new response fields, new event types and new
variables with a default that keeps the old behavior. Clients must ignore what they don't know.

## Removing or renaming

1. The old name keeps working, with an alias and a test.
2. The changelog lists it under **Deprecated**, naming the replacement and the release that
   removes it: at least two minor releases later, and not before 90 days.
3. A deprecated environment variable logs a warning at start. A deprecated API operation is
   marked `deprecated` in OpenAPI.
4. An incompatible API change that can't be done this way goes to `/api/v2`, with `/api/v1`
   served for the same period.

A security fix may skip the wait; the changelog says why.

## For contributors

`backend/tests/test_api_contract.py` fails when the code takes something away from the
snapshot. Don't refresh the snapshot to make it pass. Refresh it when a release is made, or
for a removal that has finished its deprecation period:

```powershell
uv run python -m agentforge.api_contract
```
