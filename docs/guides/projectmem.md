# Project memory with projectmem

[projectmem](https://github.com/riponcm/projectmem) keeps a log of issues, failed
attempts, fixes, decisions and notes in `.projectmem/` inside a repository and serves
it over MCP. AgentForge can use it so agents don't repeat what already went wrong in
a folder. It is optional and off until you add it.

## Install

In `backend/`:

```sh
uv pip install projectmem==0.3.7
```

The version is pinned because projectmem is young. A later `uv sync` removes packages
that are not in the lockfile; run the command again, or sync with `--inexact`.

With Docker, build the backend image with `--build-arg PROJECTMEM=1`.

## Set up

1. **Integrations → MCP servers → Add projectmem.** This adds the server with
   `--root {workspace}`, so each task talks to the memory of its own folder:

   | Tools | Mode | Read-only (planners, reviewers) |
   | --- | --- | --- |
   | `get_*`, `precheck_file(s)`, `search_events`, `start_session` | Auto | yes |
   | `log_issue`, `record_attempt`, `record_fix`, `add_decision`, `add_note` | Ask | no |
   | anything else | Off | no |

2. **Workspaces → your folder → Project memory → Initialize project memory.** This runs
   `pjm init` with git hooks, the file watcher, history import, global notes and
   `CLAUDE.md` changes switched off. Run `pjm init` yourself if you want those.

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
- AgentForge never commits `.projectmem/`. Whether to commit the summaries is up to you
  and the repository's `.gitignore`.
- A resumed task may open a new projectmem issue instead of reusing the one from
  before the restart.
