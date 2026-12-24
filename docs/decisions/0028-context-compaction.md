# ADR 0028: Summarising context compaction

- **Status:** Accepted (issue #88)
- **Date:** 2026-12-24

## Context

An agent sends its whole history on every step. The context limit of #21 is off unless set,
and what it drops is lost, so a long run either hits a context-length error or forgets.

## Decision

- An agent without a limit of its own gets one from its model's context window (the user's
  value on the provider, else the registry): 90% of the window, less the reply. The reply is
  the agent's max output tokens, else the model's maximum, capped at a quarter of the window.
  With an unknown window nothing changes. It is worked out per provider, so a fallback gets
  its own.
- At a default limit, older exchanges are replaced by a summary. `summarize` is also a
  choice for an agent's own limit; the other strategies behave as before.
- Always kept: system messages, the task, the latest exchange, and reads of the
  specification (Markdown under `docs/specs/`, or a Markdown file the task names). A tool
  call and its results stay or go together.
- The summary is one model call through the same budgets, rate limit, health tracking and
  usage records. Its input and its reply are bounded, and it does not pass through the
  compaction itself. If it fails, the history is dropped and the run goes on.
- The summary is added to the task message, labelled as a record of earlier work and not as
  instructions, because it can quote untrusted tool output.
- It changes only what is sent; the run's own history and timeline keep everything.

## Limits

- Token counts are estimates (four characters per token). At a default limit the estimate is
  raised when the provider reports more, but the first large request can still be too big.
- The summary is kept in memory: after a restart or a fallback it is written again.
- At a default limit, a single tool output too large for the window is shortened. At the
  agent's own limit the run stops with an error, as before.
- Chat and the Product Owner's calls are not compacted.
