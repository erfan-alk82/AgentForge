# ADR 0038: Evaluation harness for routing and agent quality

- **Status:** Accepted (issue #99)
- **Date:** 2026-12-24

## Context

Tiers, routing and escalation (ADRs 0024, 0025, 0027) cannot be judged without running the same
tasks on different models. Routing telemetry (ADR 0032) only reports what people happened to run.

## Decision

- `python -m agentforge.evals --models models.json` replays a fixed set of small tasks on each
  model in the file and prints success, errors, tokens, cost and time per tier and model, then
  passed runs per task. Every success rate is shown with the number of runs behind it. It is run
  by hand; CI tests the harness with a fake model and calls no real one.
- **Code decides success:** each task reads the expected files or runs its own check script. No
  model judges another.
- **Nothing of the user's is opened.** The models come from the file, keys from environment
  variables. The database, saved providers, workspaces, memory and Monitoring are never read or
  written. Each run gets a new temporary workspace, deleted afterwards. The harness stores no
  data of its own, so it has no data folder; results go to the console and, with `--json`, to a
  file.
- **Unattended approvals** apply to the harness only. The agent gets the file tools (list, read,
  search, write, edit) and nothing else: no commands, GitHub, MCP or memory. File changes are
  automatic inside the run's temporary workspace; protected paths and anything else that would
  ask are refused. The approval path of normal tasks does not change.
- **Running model-written code needs a flag.** Some checks import the code the model wrote. Those
  tasks are skipped unless `--run-model-code` is given. The check runs in a separate Python
  process, with a time limit and without the environment's secrets. This is not a sandbox: the
  code can do what the user's account can.
- **Spending:** the models and number of runs are listed first (`--dry-run` stops there), and a
  model that is not on this machine needs `--allow-remote`. `--cost-limit` needs known prices and
  stops the whole evaluation before a call that would pass it.
- Cost follows ADR 0032: unknown is shown as unknown, never as zero. A run whose model could not
  be reached is an error and is left out of the success rate.

## Limits

- The set is six small file tasks. It tells models apart on basics; it does not predict quality
  on large changes. Read small differences as noise, and use `--repeat`.
- Each run is one agent on one model. Planning, review, the verification gate and escalation are
  not replayed, and since the agent cannot run commands it cannot test its own work.
- The cost limit estimates a call's input before sending it. The reply is only counted after, so
  spending can pass the limit by about one reply. Failed requests that a provider bills without
  reporting usage are not seen.
