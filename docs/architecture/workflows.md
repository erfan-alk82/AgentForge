# Workflow Architecture

## Purpose

A workflow defines how a task moves through agents, tools, approval gates, and completion checks.

AgentForge uses LangGraph initially because it provides graph-based stateful orchestration and checkpointing. The workflow interface should remain abstract enough that the orchestration implementation can evolve.

## Workflow properties

Every workflow should define:

- A stable ID and version.
- Input schema.
- Nodes and transitions.
- Completion conditions.
- Retry and iteration limits.
- Tool and provider requirements.
- Approval gates.
- Failure and cancellation behavior.

## Example: software development

```text
User request
    |
    v
Supervisor / Planner
    |
    v
Research requirements (optional)
    |
    v
Developer creates changes
    |
    v
Automated tests
    |
    v
Reviewer checks changes
    |
    +---- defects found ----> Developer (bounded retry)
    |
    v
Human approval if required
    |
    v
Final report
```

## State

Workflow state should be typed, serializable, and versioned. Store references to large artifacts rather than embedding large files in every checkpoint.

Minimum run metadata:

- Run ID.
- Workflow ID and version.
- Creation and completion timestamps.
- Current state.
- Task and agent statuses.
- Selected provider/model metadata.
- Approval decisions.
- Artifact references.
- Error summaries.

## Reliability

- Use bounded retries with backoff.
- Distinguish retryable provider failures from invalid requests and policy denials.
- Support cancellation.
- Make tool operations idempotent where possible.
- Record enough events to diagnose a failed run.
- Do not retry destructive tool calls automatically unless the operation is demonstrably idempotent.

## Human approval

Approval is a workflow state, not a prompt instruction. When a sensitive action is requested, the execution service pauses and records the exact action, arguments, target, and reason. A user decision resumes or rejects the operation.

## Resource-aware execution

On modest local hardware, workflow scheduling should limit concurrent model calls. Parallelize independent lightweight steps only when memory and provider limits permit.
