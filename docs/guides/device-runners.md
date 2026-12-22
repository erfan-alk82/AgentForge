# Working from a second device

One AgentForge server, several computers, each with its own checkout (ADR 0019).

## On the server

1. Run it in [users mode](authentication.md) and give each person an account and a
   [project](projects.md) role of member or higher.
2. Make it reachable: put TLS in front of it and add its host name to
   `AGENTFORGE_ALLOWED_HOSTS`.

## On your computer

Install AgentForge (no database or model keys needed), check out the project, then:

```powershell
agentforge runner --server https://agentforge.example --folder D:\code\project
```

It asks for your user name and password, then waits. Open the server's UI, start a task and
pick your device under **Device**. File reads, changes and commands happen in your folder;
changes and commands wait for your approval.

Options: `--name`, `--project`, `--no-commands` (never run a shell), `--insecure` (plain
`http` on a network you trust). Stop it with Ctrl+C.
