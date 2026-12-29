# Command line

`agentforge` uses the same HTTP API as the web app. Start a server with `agentforge serve`, or add
`--local` to a command to start one just for it. In `backend`, run it as `uv run agentforge`; to
install it on its own, use `uv tool install ./backend`.

```powershell
agentforge run "Add a test for the parser" --workspace C:\work\project --team
```

| Command | What it does |
| --- | --- |
| `serve`, `doctor` | Run the API; [check the setup](doctor.md) |
| `run "task"` | Start a task, follow its timeline and answer approvals |
| `runs list\|show\|cancel\|continue` | Earlier and running tasks |
| `chat` | Streaming chat; `--model` takes a provider name, `--message` sends one |
| `providers\|agents\|workflows\|skills\|workspaces list\|add\|edit\|remove` | Manage them |
| `settings permissions` | Show or set `--files`, `--commands`, `--github` to `ask`, `auto` or `off` |

## Packages

```sh
agentforge packages export --workflow "Plan, build, review" > team.agentpkg.json
```

Takes `--agent` and `--workflow` (both repeatable), `--name`, `--version`, `--description`,
`--author`, `--license` and `--changelog`. Warnings about private-looking text go to standard
error. See [agent packages](agent-packages.md).

## Approvals

When a task asks, the whole action is shown and you answer `y`, `n` or `note` (reject with a
reason). Nothing is approved without your answer. Without a terminal the command stops with status
3 and leaves the approval for the web app; `--reject-approvals` rejects instead, for CI.

## Adding and editing

Give fields as `--set key=value` or as JSON with `--from-file` (field names are those of
[the API](api.md)). Keys never go on the command line:

```powershell
agentforge providers add --set name=Example --set kind=openai_compatible --set base_url=https://models.example.com/v1 --set model=example-model --api-key-env EXAMPLE_API_KEY
```

## Connecting

- `--server` or `AGENTFORGE_SERVER` names another server; plain `http` to another host needs
  `--insecure`.
- A server on this machine uses its local token from the data folder. Elsewhere set
  `AGENTFORGE_TOKEN`, or sign in with `--user NAME`. The local token is never sent to another host.
- `--local` refuses when a server already answers on the configured port. Don't use it while a
  server on another port uses the same database: starting marks unfinished tasks as interrupted.

## Exit status

`0` success, `1` failure, `2` wrong arguments, `3` waiting for an approval, `130` cancelled.
`--json` prints JSON (one object per line while following a task).
