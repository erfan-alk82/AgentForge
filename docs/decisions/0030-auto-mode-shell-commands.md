# ADR 0030: Which shell commands auto mode runs without asking

- **Status:** Accepted (issue #98)
- **Date:** 2026-12-24

## Context

File tools are confined to the workspace, ask before touching folders that can run code, follow
the file-change setting and show recorded decisions. A shell command could make the same change
without any of that: with commands on Auto, only a list of destructive patterns asked. A list of
what to stop can never be complete, because a shell has endless spellings.

## Decision

- With commands on **Auto**, a command runs unasked only when every part of it is understood:
  each program is known, each option of it is harmless, and each path stays inside the
  workspace. Anything else asks. This holds for both POSIX `sh` and Windows PowerShell, and is
  implemented in `agent/shell_guard.py` without new dependencies.
- The same change gets the same treatment as through a file tool: protected folders always ask;
  a command that writes files asks unless file changes are on Auto; recorded decisions about
  those files are looked up and shown; `git push` asks unless GitHub actions are on Auto.
- Deleting files and rewriting many files at once (formatters and `--fix`) always ask, since
  the affected files can't be checked one by one.
- The destructive-command patterns remain, and were widened.
- The project's own test and lint commands (ADR 0026) are written by a project owner. They keep
  the previous rule: they run unless they match a destructive pattern.
- A command for a device runner is read as both shells, and both have to agree, because the
  server doesn't know the device's shell or files.

## Consequences

- Auto mode asks more often than before: unknown programs, variables, substitutions, script
  blocks and installs all wait for a person. Tools can be added to the list as they are needed.
- Adding a program means adding its rule and tests, including the options that write or run
  other things.

## Limits

- **This is a safety net, not a sandbox** (#19). Tests, scripts, build tools and git hooks run
  whatever code is in the workspace, with the access of your user account. With file changes on
  Auto an agent can write such code and then run it.
- The command is read before it runs; files can change in between.
- On a device runner, links on the device that point outside its folder can't be seen.
