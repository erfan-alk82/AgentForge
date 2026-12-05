# Model Routing and Provider Abstraction

## Goals

The model layer should let AgentForge use local and hosted inference without coupling agent logic to a vendor SDK.

## Provider interface

A provider adapter should expose a consistent asynchronous interface for:

- Listing or validating configured models where supported.
- Chat or response generation.
- Streaming output where supported.
- Health checks.
- Structured error mapping.
- Timeouts and cancellation.

The common request schema should include model ID, messages, generation parameters, timeout, and optional structured-output requirements. Provider-specific options belong in an explicit metadata field rather than leaking through every agent.

## Initial providers

1. **Ollama:** first-class local inference adapter.
2. **LiteLLM:** optional compatibility gateway for supported providers.
3. **Direct adapters:** only added when a concrete use case requires behavior not covered by the gateway.

Avoid maintaining duplicate provider integrations without a reason.

## Routing policy

Routing should consider:

- Agent role and required capabilities.
- Configured model availability.
- Context-window requirements.
- Structured output and tool-call support.
- Latency and health.
- User-configured cost ceiling.
- Rate limits and provider quotas.
- Local resource constraints.

The router should be deterministic where possible. LLM-based routing may suggest a choice, but policy constraints must be enforced in code.

## Fallback behavior

Fallback is allowed only when:

- The alternate model is configured and enabled.
- It supports the required task capabilities.
- The request is safe to retry.
- The retry budget is not exhausted.
- Any privacy policy permits sending the data to that provider.

A local-only task must never silently fall back to a cloud provider.

## Free-tier providers

A provider described as free may have quotas, rate limits, changing terms, or no availability guarantee. AgentForge must not promise unlimited free inference.

Track provider usage where data is available. Do not automatically retry rate-limited requests in a tight loop.

## Secrets and privacy

- Provider credentials are backend-only.
- Redact credentials from logs and error messages.
- Do not send private workspace content to hosted providers unless the user has enabled that provider and the workflow policy permits it.
- Show the selected provider/model in run metadata.
- Allow users to configure local-only mode.

## Local resource-aware routing

The local router may use configured memory and VRAM estimates, but must treat them as advisory because actual memory usage depends on model quantization, context length, concurrent requests, and other GPU processes.

For a 6 GB GPU, the default profile should serialize model-heavy work and avoid assuming that multiple 7B/8B models fit in VRAM simultaneously.
