# Observability and Run Tracing

## Goals

Users and contributors should be able to understand what a workflow did, which agents and models were used, where time was spent, and why a run failed.

## Event model

A run should emit structured events such as:

- `run.created`
- `workflow.started`
- `agent.started`
- `model.requested`
- `model.completed`
- `tool.requested`
- `approval.required`
- `approval.decided`
- `tool.completed`
- `agent.completed`
- `workflow.failed`
- `run.completed`

Event names and schemas must be versioned before being treated as public API.

## Required metadata

Where available, record:

- Run, task, and agent identifiers.
- Provider and model identifier.
- Start/end timestamps and duration.
- Retry count.
- Token usage and cost metadata supplied by provider.
- Tool identifier and outcome.
- Approval state.
- Sanitized error category.

## Privacy

Do not log API keys, authorization headers, full environment variables, or private file contents by default. Prompt and response capture should be configurable, clearly disclosed, and subject to retention controls.

## UI

The React dashboard should show a chronological run timeline, current status, pending approvals, and sanitized failure details. It should not expose internal secrets or unrestricted raw environment data.
