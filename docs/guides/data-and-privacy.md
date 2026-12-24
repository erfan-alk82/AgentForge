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

**Settings → Retention** (project owners) deletes a project's task timelines, finished tasks or chats after a number of days. Every rule is off until you turn it on, and you see what it will delete before it does. Running tasks, tasks that can resume, tasks the tracker or a specification points at, the audit log and the usage and cost figures per model are never deleted. Backups made earlier still hold deleted data.

## Export and import

**Settings → Export and import** (project owners) saves one JSON file with the project's workflows, team roles, chats and finished tasks, plus the agents and skills. You get only the chats and tasks you can read yourself.

Not in the file, so set them up again after importing: model providers and API keys, GitHub tokens, MCP servers, users and passwords, the encryption key, approval defaults, workspaces, memory, specifications, the tracker, unfinished tasks and the audit log. Chats, prompts and tool output are in the file as written, so it can contain secrets somebody typed or a tool printed. Protect it like a backup.

Importing adds copies and overwrites nothing, unless you ask to replace the team roles and default workflow. It is all or nothing, limited to 50 MB, and imported skills go through the security scan. A file with agents or skills needs an admin, because every project shares them. Old history that a retention rule covers is deleted again at the next hourly pass.

## Cloud providers

A cloud provider receives data sent in inference requests. AgentForge must show which provider is selected and honor local-only mode. Users are responsible for reviewing the provider's privacy terms.

## Backups

Backups may contain sensitive prompts, outputs, and metadata. Protect them like other private user data. Do not upload backups to public issue trackers.

## Telemetry

No analytics or telemetry should be enabled by default in the initial local-first release. If optional telemetry is introduced, it must be documented, minimized, and opt-in.
