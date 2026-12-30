# MCP servers

AgentForge can give agents tools from [Model Context Protocol](https://modelcontextprotocol.io)
servers. It supports local servers that speak MCP over stdin/stdout (the most common kind,
for example the reference `filesystem`, `git` or `fetch` servers). HTTP-based servers are not
supported yet.

## Add a server

1. Open **Integrations → MCP servers → Add server**.
2. Enter a name (letters, digits, `-` and `_`), the command and its arguments, one per line.
   Example for the reference filesystem server:

   | Field     | Value                                                            |
   | --------- | ---------------------------------------------------------------- |
   | Command   | `npx`                                                            |
   | Arguments | `-y` / `@modelcontextprotocol/server-filesystem` / `D:\projects` |

3. Add environment variables the server needs as `NAME=value`, one per line (for example an
   API token). Values are stored in the local database like provider keys. They are never sent
   back to the browser and never reach a model, and they are removed from error messages.
   When you edit a server, a bare `NAME` keeps its saved value and deleting a line removes it.
4. Press **Discover tools**. AgentForge starts the server, lists its tools and stops it again.
   Later the list folds away behind a line such as "3 tools: 1 on Auto, 2 off".

## Choose what agents may use

Every discovered tool starts **Off**. For each tool choose:

- **Off**: agents never see the tool.
- **Ask**: each call waits for your approval in the task timeline, with its arguments.
- **Auto**: calls run without asking. Use this only for tools you trust, such as read-only ones.

These per-tool modes replace the general approval settings for MCP tools. A server's
**Enabled** switch turns all its tools off at once without losing your choices. Running
**Discover tools** again keeps the modes of the tools you already had; new tools start off.
Changing the command or arguments clears the tool list, because it may now be a different
program.

Only agents that act (single-agent tasks and executors) get MCP tools. Planners and reviewers
stay read-only. Agents see a tool as `mcp_<server>_<tool>`.

## How it runs

- A task starts each server it uses the first time an agent calls one of its tools, and stops
  it when the task ends. Nothing runs in the background between tasks.
- The server runs as your user account with the environment of AgentForge plus the variables
  you set. **It is not sandboxed**: only add servers you trust, as you would any program.
- Tool results are passed to the model as text. Images and other non-text content are
  replaced by a short note.
- In Docker the command runs inside the backend container, so it must exist there (the image
  does not include Node.js; `npx`-based servers work in a local install).

## The task's folder: `{workspace}`

Write `{workspace}` in a server's arguments or environment values and AgentForge
replaces it with the folder of the task that uses the server. Such a server is also
started in that folder. For example, `--root` + `{workspace}` pins a repository-aware
server to the current task's repository. Tool discovery runs the server in an empty
temporary folder, because there is no task yet.

## Tools for planners and reviewers

Planners and reviewers get an MCP tool only if it is turned on **and** marked
**Read-only**. The mark is your statement that the tool changes nothing; AgentForge
cannot verify it. Ask / Auto still applies.

See [projectmem.md](projectmem.md) for a ready-made setup that uses both.
