# Project memory with projectmem

[projectmem](https://github.com/riponcm/projectmem) keeps a log of issues, failed
attempts, fixes, decisions and notes in `.projectmem/` inside a repository and serves
it over MCP. AgentForge can use it so agents don't repeat what already went wrong in
a folder.

## Set up

There is nothing to do. projectmem is installed with AgentForge (Docker, `uv sync`,
`uv tool install`), and:

1. **On first start** AgentForge adds it under **Integrations → MCP servers**, with
   `--root {workspace}`, so each task talks to the memory of its own folder:

   | Tools | Mode | Read-only (planners, reviewers) |
   | --- | --- | --- |
   | `get_*`, `precheck_file(s)`, `search_events`, `start_session` | Auto | yes |
   | `log_issue`, `record_attempt`, `record_fix`, `add_decision`, `add_note` | Ask | no |
   | anything else | Off | no |

2. **When a task starts in a folder** that has no `.projectmem/` yet, AgentForge creates
   it by running `pjm init` with git hooks, the file watcher, history import, global notes
   and `CLAUDE.md` changes switched off. You can also do this ahead of time from
   **Workspaces → your folder → Project memory**.

To turn it off, switch the server off or remove it (a removed server is not added again).
`AGENTFORGE_PROJECTMEM=0` disables both automatic steps.

## What you get

- **Agents** can read the summary, search past events and precheck files.
- **Approval prompts** for `write_file` and `edit_file` show projectmem's warnings about
  the file (failed attempts, open issues, churn, possibly stale decisions). AgentForge
  calls `precheck_file` itself, only while that tool is on Auto and marked read-only.
  If the server is slow or fails, the prompt appears without warnings.
- **The workspace page** shows `.projectmem/summary.md`.

## Recording outcomes (opt-in)

Turn on **Record task outcomes** on the projectmem server. In folders that have a
`.projectmem/`, AgentForge then writes:

| When | Calls |
| --- | --- |
| A reviewer sends work back | `log_issue` (once per task), `record_attempt` with outcome `failed` |
| A team task finishes with the reviewer's approval | `log_issue` (if not yet), `record_fix` |
| You reject an action and leave a note | `add_note`, with the file as location |

These are triggered by the workflow, not by a model. Each write follows its tool's
mode, so with the default **Ask** you approve every one of them. An unparseable review
is never recorded as a fix. A failed write is shown in the task and does not fail it.

## Notes

- The server runs unsandboxed with your rights, like any MCP server.
- **Sharing with your team:** the log travels with the repository. Commit `.projectmem/`
  (check that `.gitignore` does not exclude it) and read the diff first, as for any other
  file: AgentForge masks what looks like a credential in what it records itself, but not in
  what agents or `pjm` write. AgentForge never commits it for you and does not sync it
  ([ADR 0044](../decisions/0044-team-memory.md)). Teammates' entries reach agents as tool
  output, which is data, not instructions.
- A resumed task may open a new projectmem issue instead of reusing the one from
  before the restart.
