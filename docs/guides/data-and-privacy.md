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

**Settings → Retention** (project owners) deletes a project's task timelines, finished tasks or chats after a number of days. Every rule is off until you turn it on, and you see what it will delete before it does. Running tasks, tasks interrupted by a restart, tasks the tracker or a specification points at, the audit log and the usage and cost figures per model are never deleted. Backups made earlier still hold deleted data.

## Export and import

**Settings → Export and import** (project owners) saves one JSON file with the project's workflows, team roles, chats and finished tasks, plus the agents and skills. You get only the chats and tasks you can read yourself.

Not in the file, so set them up again after importing: model providers and API keys, GitHub tokens, MCP servers, users and passwords, the encryption key, approval defaults, workspaces, memory, specifications, the tracker, unfinished tasks and the audit log. Chats, prompts and tool output are in the file as written, so it can contain secrets somebody typed or a tool printed. Protect it like a backup.

Importing adds copies and overwrites nothing, unless you ask to replace the team roles and default workflow. It is all or nothing, limited to 50 MB, and imported skills go through the security scan. A file with agents or skills needs an admin, because every project shares them. Old history that a retention rule covers is deleted again at the next hourly pass.

## Cloud providers

A cloud provider receives data sent in inference requests. AgentForge must show which provider is selected and honor local-only mode. Users are responsible for reviewing the provider's privacy terms.

## Backups

Backups may contain sensitive prompts, outputs, and metadata. Protect them like other private user data. Do not upload backups to public issue trackers.

**Settings → Backups** (admins) backs up the SQLite database now or on a schedule, which is off until you set it. Files go to `backups/` in the data folder. Only the newest ones made there are kept, as many as you choose; backups made before upgrades or with `agentforge backup` are left alone. The page shows when the last one worked and why one failed. With PostgreSQL AgentForge makes no backups: use `pg_dump` or your database host.

A backup holds API keys and tokens encrypted. **The encryption key is not in it**, and without it they can't be read after a restore. Keep a copy of whichever you use: `AGENTFORGE_SECRET_KEY`, the `secret.key` file in the data folder, or the entry in your system's key store.

To restore, stop AgentForge and run:

```powershell
agentforge restore data/backups/scheduled-20260101-000000-000000.db
```

Use the file you want, in your own data folder. The database it replaces is saved first.

## Delete everything

**Settings → Delete everything** shows what will be deleted, then asks you to type a name. It can't be undone, and it is refused while tasks are running.

| | A project (its owner) | The installation (an admin) |
| --- | --- | --- |
| Tasks, chats, workflows, memory, specifications, tracker | that project's | all |
| Workspace entries and project settings | that project's | all |
| Providers and keys, agents, skills, MCP servers, other projects, GitHub tokens, all settings | kept | deleted |
| To confirm, type | the project's name | `AgentForge` |

What always stays:

- User accounts and sign-ins.
- The audit log. It is append-only and records who did what, including the command or file of an agent's actions, and the erase itself.
- Backups made earlier. Delete them from the backups folder yourself.
- Your workspace folders and repositories, with their files, branches and projectmem data, and copies on device runners.
- The encryption key and other files in the data folder.

Export first if you may want the data back. An export covers one project; for the whole installation, make a backup.

## Telemetry

No analytics or telemetry should be enabled by default in the initial local-first release. If optional telemetry is introduced, it must be documented, minimized, and opt-in.
