# ADR 0014: projectmem as the per-workspace experience store

Status: accepted (issue #51)

## Context

Agents start each task without knowing what already failed in a folder. The memory
graph (ADR 0011, #3) stores knowledge in AgentForge's database. projectmem stores typed
events in the repository itself and already ships summaries and pre-action checks.

## Decision

- Integrate projectmem as an ordinary stdio MCP server, never imported. It is a pinned
  dependency and is set up automatically, so it works without manual steps
  (`AGENTFORGE_PROJECTMEM=0` opts out). The generic additions are a `{workspace}` placeholder and a per-tool,
  user-set read-only flag.
- The two memories stay separate. **projectmem** is the per-workspace *experience* log
  (what was tried and how it went), shared with other tools working in the repository.
  **The memory graph** remains AgentForge's curated *knowledge*, with proposals,
  confirmation and decision guards. Neither syncs into the other.
- Precheck warnings are advisory. Unlike a recorded decision in the memory graph, they
  never force an approval and a failed lookup does not block one.
- Outcomes are recorded by the deterministic supervisor, opt-in per server, and go
  through the existing Off / Ask / Auto modes. Every recorded fix or attempt names an
  issue the run opened itself, so it cannot close an unrelated issue.

## Consequences

- AgentForge depends on projectmem's tool names and on two output formats
  (`projectmem precheck:` and `#<id>`), pinned to 0.3.7 and reviewed on upgrade.
- The read-only flag is a trust statement by the user; it is not enforced.
