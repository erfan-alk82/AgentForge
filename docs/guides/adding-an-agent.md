# Adding an Agent

AgentForge aims to make common agent roles configurable without requiring changes to the orchestration engine.

## Before adding one

Decide:

- The agent's single responsibility.
- Required input and output schemas.
- Model capabilities needed.
- Tools it genuinely requires.
- Maximum iterations and timeout.
- Whether it can access private or external data.
- What constitutes successful completion.

## Example configuration

```yaml
id: data_analyst
name: Data Analyst
description: Analyzes structured datasets and reports findings.

role: data_analysis

model:
  provider: ollama
  model: qwen3:4b

tools:
  - workspace_read
  - csv_inspect
  - python_analysis

limits:
  max_iterations: 5
  timeout_seconds: 240

permissions:
  filesystem: read_only_workspace
  network: false
  shell: false
```

The example illustrates the intended direction. The exact schema is not stable until implemented and versioned.

## Implementation steps

1. Add a validated agent configuration.
2. Register the agent through the agent registry.
3. Define its task input and result schema.
4. Add only the minimum required tools.
5. Add unit tests for configuration and behavior.
6. Add an integration test using a mock model provider.
7. Document limitations and expected outputs.

## Safety

Do not rely on the agent's prompt to enforce permissions. Tool authorization must be checked by the application. An agent must not be able to grant itself additional tools or broader filesystem access.
