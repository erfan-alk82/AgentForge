# API Contracts

## Principles

- Use versioned routes for public APIs, beginning with `/api/v1`.
- Validate request and response payloads.
- Return structured error responses.
- Keep provider-specific payloads behind the provider abstraction.
- Never expose secrets or internal filesystem paths unnecessarily.
- Document endpoints through FastAPI's OpenAPI output.

## Endpoints

The server generates the reference from its code. See the [API guide](../guides/api.md) for
where to find it, authentication and the main flows.

## Streaming

Use Server-Sent Events for one-way run progress initially unless bidirectional real-time interaction is required. WebSockets can be introduced later if justified.

## Errors

Errors carry a stable machine-readable code and a safe human-readable message:
`{"error": {"code": "…", "message": "…"}}`. Never return stack traces, credentials or raw
provider secrets to the browser.
