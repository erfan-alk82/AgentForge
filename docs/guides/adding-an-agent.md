# Adding an Agent

AgentForge aims to make common agent roles configurable without requiring changes to the orchestration engine.

## Start from a template

**Agents & workflows → Agents → Start from a template** adds a ready-made agent in one click:

| Template | Role | Tools | Suggested skills |
| --- | --- | --- | --- |
| Researcher | executor | read files, GitHub read (read-only) | deep-research, search-first |
| Full-stack developer | executor | read, write, run commands | frontend-patterns, backend-patterns, api-design |
| Test writer | executor | read, write, run commands | tdd-workflow, e2e-testing |
| Docs writer | executor | read, write (no commands) | docs-governance |
| Security reviewer | reviewer | read files (read-only) | security-review |

Each template sets instructions, tools and a turn limit. The new agent is an ordinary agent:
edit or delete it like any other. Adding the same template twice gives "Test writer 2".

Suggested skills that are already installed are attached. Any that are not are listed after
adding, so you can install them on the Skills page and attach them in the editor. Templates
grant no extra rights: every write or command still needs your approval.

API: `GET /api/v1/agents/templates`, `POST /api/v1/agents/templates/{key}`. The POST returns
`{agent, attached_skills, missing_skills}`. Templates are defined in
`backend/agentforge/agent_templates.py`.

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

This YAML is a design sketch: AgentForge does not read it. To write agents as a file, use an
[agent package](agent-packages.md); [the examples](../../examples/README.md) are tested.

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
