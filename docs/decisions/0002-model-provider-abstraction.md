# ADR 0002: Provider-Neutral Model Interface

- **Status:** Accepted
- **Date:** 2026-12-05

## Context

AgentForge should support local inference and multiple hosted providers without tying agent implementations to a vendor SDK.

## Decision

Define a provider interface owned by AgentForge. Implement Ollama first. Add an optional LiteLLM-backed adapter for broad provider compatibility. Agent and workflow code must call the internal interface rather than provider-specific clients.

Provider-specific features must be represented explicitly and capability-checked. A provider adapter must normalize errors, timeouts, streaming, and model metadata where possible.

## Consequences

### Positive

- Agents can switch models without code changes.
- Provider tests can use mocks.
- Local-only policies can be enforced centrally.
- New providers can be added independently.

### Negative

- The abstraction must handle differences in tool calling, structured output, and streaming.
- The common interface may not expose every vendor-specific feature.
- Provider capability metadata requires maintenance.

## Revisit when

A provider feature cannot be represented safely or cleanly through the current interface. Prefer explicit extension points over leaking vendor-specific behavior into agent code.
