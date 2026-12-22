# Projects and roles

Projects matter in [users mode](authentication.md). Each has its own tasks, chats, workflows,
workspaces, memory and default permissions.

| Role | May |
| --- | --- |
| viewer | read the project |
| member | also run tasks, decide approvals, chat, edit memory and workflows |
| owner | also change default permissions, members, and rename or remove workspaces |
| administrator | everything, in every project, plus providers, agents, skills, MCP servers, packages, integrations, new projects and server folders |

1. An administrator creates a project in **Settings → Projects** and adds its workspace
   (a folder no other project uses).
2. An owner adds people by user name and picks their role.
3. Each person chooses the project to work in under **Settings → Projects**.

Who did what is at `GET /api/v1/audit` (owners see their project, administrators everything).
