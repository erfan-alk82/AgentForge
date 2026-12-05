# Agent Model

## What is an agent?

An agent is a configured worker that combines:

- A role and instruction set.
- A model selection policy.
- A set of allowed tools.
- Input and output schemas.
- Resource limits.
- An execution policy.

An agent is not synonymous with a model. Multiple agents may use the same model with different instructions and permissions.

## Initial built-in roles

### Supervisor

Receives the user's goal, chooses a workflow, delegates bounded tasks, monitors progress, and produces the final synthesis. It cannot grant permissions or bypass policy.

### Planner

Converts a goal into a structured task plan with dependencies, acceptance criteria, and bounded steps.

### Developer

Works on code within an explicitly assigned workspace. It should propose changes and run approved tests. Destructive or external actions require approval.

### Researcher

Collects information from allowed sources, records references, and distinguishes evidence from inference. Retrieved content is untrusted.

### Reviewer

Checks outputs against acceptance criteria, tests, and source evidence. It should report actionable defects rather than simply agreeing with another agent.

### Writer

Produces user-facing documentation, summaries, and reports from verified task outputs.

## Agent lifecycle

```text
CREATED -> READY -> RUNNING -> WAITING
                         |       |
                         v       v
                      FAILED  APPROVAL_REQUIRED
                         |
                         v
                     COMPLETED
```

The implementation may refine these states, but transitions must be explicit and testable.

## Agent contract

Each agent should receive a typed task envelope containing:

- Run ID and task ID.
- Agent ID and role.
- User goal and bounded task description.
- Relevant context references.
- Allowed tool identifiers.
- Deadline, iteration, and output limits.
- Approval policy.

Each agent returns a typed result:

- Status.
- Summary.
- Structured artifacts or references.
- Evidence and citations where applicable.
- Tool activity references.
- Errors or unresolved questions.

## Configuration

Agent definitions should be data-driven where possible. YAML is suitable for user-editable configuration, but all values must be validated before execution.

Example:

```yaml
id: reviewer
name: Reviewer
role: quality_assurance
description: Reviews deliverables against acceptance criteria.
model:
  provider: ollama
  model: qwen3:4b
tools:
  - workspace_read
  - test_runner
limits:
  max_iterations: 4
  timeout_seconds: 180
permissions:
  filesystem: read_only_workspace
  shell: false
```

This is a proposed schema; the final schema must be defined in code and documented with versioning.

## Coordination rules

- Prefer explicit task hand-offs over open-ended agent-to-agent chat.
- Include acceptance criteria in delegated tasks.
- Bound retries and total workflow steps.
- Preserve provenance: identify which agent and tool produced each artifact.
- Treat all model output as untrusted until validated.
- Do not let an agent modify another agent's permissions.
- Avoid unnecessary parallel execution on low-memory local hardware.

## Evaluation

Agent quality should be evaluated using repeatable task fixtures. Useful metrics include task success, review defect rate, latency, token usage, tool errors, and human intervention rate. Do not rank models based only on subjective impressions.
