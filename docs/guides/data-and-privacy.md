# Data and Privacy

## Data categories

AgentForge may handle:

- Configuration and provider metadata.
- Task prompts and workflow state.
- Agent outputs and generated artifacts.
- Tool execution metadata.
- Optional model usage metadata.
- Credentials for explicitly configured providers.

## Storage defaults

The initial local installation should store operational data in a clearly identified user data directory. Model weights should remain under the inference runtime's configured model directory. Large artifacts should not be embedded in the database.

## Retention

Retention controls should be configurable. Users should be able to inspect and delete run history, memory records, and generated artifacts, subject to documented backup behavior.

## Cloud providers

A cloud provider receives data sent in inference requests. AgentForge must show which provider is selected and honor local-only mode. Users are responsible for reviewing the provider's privacy terms.

## Backups

Backups may contain sensitive prompts, outputs, and metadata. Protect them like other private user data. Do not upload backups to public issue trackers.

## Telemetry

No analytics or telemetry should be enabled by default in the initial local-first release. If optional telemetry is introduced, it must be documented, minimized, and opt-in.
