# Checking your setup

`agentforge doctor` prints one line for each check and exits with status 1 when any check fails.

```powershell
agentforge doctor
```

| Check | What it looks at |
| --- | --- |
| Python | The version is 3.11 or newer |
| Data folder | `AGENTFORGE_DATA_DIR` can be written |
| Database | The SQLite file or PostgreSQL server, and its schema version |
| Workspace roots | Every `AGENTFORGE_WORKSPACE_ROOTS` folder exists |
| Providers | Each one answers a request for its model list, with the time it took |
| GitHub | The saved token still works |
| Rust engine | Whether the optional extension is installed and which engines are used |
| Container, Command sandbox | How and where commands run |

The marks are `ok`, `!!` (worth a look), `FAIL` and `--` (information).

- Listing models uses no tokens. `--model-call` sends each provider a small chat request instead,
  which a paid API bills.
- Providers and GitHub are checked only when the database schema is current, so `doctor` never
  upgrades a database. Start AgentForge once first.
- With `AGENTFORGE_AUTH=users`, each person connects their own GitHub account, which `doctor`
  cannot see.
- `--json` prints `{"ok": …, "checks": [{"name", "state", "summary", "details"}]}`.

No key, token or database password is ever printed.
