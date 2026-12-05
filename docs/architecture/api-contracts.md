# API Contracts

## Principles

- Use versioned routes for public APIs, beginning with `/api/v1`.
- Validate request and response payloads.
- Return structured error responses.
- Keep provider-specific payloads behind the provider abstraction.
- Never expose secrets or internal filesystem paths unnecessarily.
- Document endpoints through FastAPI's OpenAPI output.

## Initial endpoint candidates

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Process health |
| GET | `/api/v1/status` | Application and provider status |
| POST | `/api/v1/runs` | Create a workflow run |
| GET | `/api/v1/runs/{run_id}` | Retrieve run state |
| POST | `/api/v1/runs/{run_id}/cancel` | Request cancellation |
| GET | `/api/v1/runs/{run_id}/events` | Stream run events |
| GET | `/api/v1/agents` | List configured agents |
| GET | `/api/v1/providers` | List configured provider metadata |
| GET | `/api/v1/approvals` | List pending approvals |
| POST | `/api/v1/approvals/{approval_id}` | Approve or reject a pending action |

These are proposed endpoints, not a claim that they already exist.

## Streaming

Use Server-Sent Events for one-way run progress initially unless bidirectional real-time interaction is required. WebSockets can be introduced later if justified.

## Errors

Errors should include a stable machine-readable code, safe human-readable message, and request/run correlation ID. Never return stack traces, credentials, or raw provider secrets to the browser.
