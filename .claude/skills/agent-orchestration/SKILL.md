---
name: agent-orchestration
description: Design supervisor, planner, router, worker agents and multi-agent workflows.
---

# Multi-Agent Orchestration

- Give every agent a narrow role, clear inputs and structured outputs.
- Keep the supervisor responsible for task decomposition and coordination.
- Set limits for iterations, tool calls, time and token consumption.
- Define timeouts, cancellation and failure recovery.
- Validate agent outputs before passing them to other agents.
- Avoid infinite delegation loops and uncontrolled agent spawning.
- Record task state and meaningful events.
- Use deterministic workflows where possible; use an LLM when judgment is needed.
