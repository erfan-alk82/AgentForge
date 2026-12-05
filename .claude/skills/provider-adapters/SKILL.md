---
name: provider-adapters
description: Implement model provider adapters, routing, free-tier quotas and local model fallbacks.
---

# Model Providers and Routing

- Use a provider-neutral interface.
- Keep provider-specific request and response formats inside adapters.
- Track model capabilities, context limits, latency and availability.
- Handle rate limits, retries, timeouts and quota exhaustion.
- Provide fallback routing without silently changing task requirements.
- Never assume a subscription provides API credentials.
- Never hardcode secrets.
- Support local inference and offline-friendly operation where possible.
- Log usage metadata without logging secrets or private prompts unnecessarily.
