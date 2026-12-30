# ADR 0057: Starting tasks from a label

- **Status:** Accepted
- **Date:** 2026-12-29
- **Issue:** [#207](https://github.com/erfan-alk82/AgentForge/issues/207), part of [#201](https://github.com/erfan-alk82/AgentForge/issues/201)

## Decision

- **Off by default, per repository**; only the project's owner turns it on, and the tasks run with
  that person's rights until they lose the role.
- **Polling every two minutes**, so nothing needs to reach the installation.
- **The label counts only from a person with write access**, looked up when the task starts.
- **The started task asks before it changes anything**, whatever the project's permissions, command
  rules, MCP tool modes or repository rules say. The mark is stored with the task, so it holds after
  continuing it and in every task that follows up on it.
  The issue text is untrusted, as in ADR 0053.
- **Each label event is written down before the task starts**, so it runs at most once, also
  after a restart. A daily limit per repository, and one task at a time.

## Consequences

AgentForge refuses to set the trigger label itself. Its progress comment is fixed text that no
trigger reads.

## Added later (#207)

- **Webhooks are optional and only a hint.** The route needs no sign-in; it checks
  `X-Hub-Signature-256` against a secret an administrator set (stored sealed), takes each body and
  delivery id once, and then only looks again. Nothing in a delivery is read as data. Without a
  secret the route does not exist.
- **Conditional requests** for every REST read, kept per token, so one account's answers are never
  given to another. The watching slows from two minutes to thirty while nothing changes, which
  also covers GitHub asking to wait.
- **Background refresh** of connected repositories, with an owner's connection; a repository or the
  project default can switch it off.
- **Add to the board** as the other choice to starting, and a daily **token** budget. Tokens, not
  money: every provider reports them, prices are not always known, and money budgets stay per
  provider.
- **One progress comment**, off by default. Nobody is there to approve it, so it is posted only
  where the repository allows comments without asking. Its text is fixed, so nothing private can be
  in it. A hidden marker finds it again after a lost reply.
- **Milestones and Projects are read, not written.** A milestone's or an epic's open issues are
  imported onto the board in "blocked by" order; nothing starts. Sub-issues in other repositories
  are left out.
