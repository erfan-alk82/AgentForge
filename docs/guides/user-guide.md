# User guide: tasks, workflows and chat

This guide follows a first day with AgentForge. Install it first
([installing](installation.md)).

## 1. Connect a model

**AI providers → Add provider**: paste an API key, or choose a local server such as Ollama or
LM Studio. Press **Test**. Agents need a model that supports tool (function) calling.
See [providers](providers.md) for quotas, budgets and fallbacks. An API key is billed
separately from a chat subscription.

## 2. Start a task

**New task**: describe what you want in plain language, choose a model and a workspace folder,
and start it (<kbd>Ctrl</kbd>/<kbd>⌘</kbd> + <kbd>Enter</kbd> in the task box).

- **Single agent** is one agent working through the task.
- **Team** runs a workflow. In the default one a planner writes steps, an executor carries
  them out and a reviewer checks the result and can send it back once.

You can also attach files (drop them on the task box), pick files from the workspace, give
earlier tasks as context, apply installed [skills](skills.md), and change what agents may do
without asking for this task only.

A workspace is a folder. File tools cannot leave it. Shell commands run as your user account
and **can** reach outside it, which is why they ask first. This is not a sandbox.

## 3. Watch and decide

The task page shows the agents, their plan, every tool call and the tokens used. Agents read
files without asking. Changing a file, running a command or acting on GitHub waits for you:
see [approvals](approvals.md). In **Settings** each of the three kinds can be set to ask
(default), run without asking, or not be offered at all. Some risky commands, such as
recursive deletes and force pushes, ask even when commands run without asking. The list is a
safety net, not a complete one.

- **Stop** cancels a running task.
- **Continue** appears on a task that failed, was cancelled or was stopped by a restart.
  It shows which agents are kept and which go on, why the task stopped and what to do
  about it. You can pick another model (for every agent or only the one that stopped), a higher
  step limit, other permissions or an extra instruction. If files in the folder changed since,
  you are asked first. The agent that stopped picks up after its last step; if a command or
  write was running then, it is told the outcome is unknown and repeating it asks you. From a terminal: `agentforge runs resume <id> --provider <name>`.
- **Paused** tasks stopped for something a person or time can fix (quota, sign-in, outage,
  budget, step limit). They are listed under Approvals; continue or stop them. **Pause** holds a
  running task after its current step. Under Settings, a project owner can let tasks continue by
  themselves after quotas and outages; this is off by default.
- A finished task can be continued with a follow-up in the same folder.

## 4. Shape the team

**Agents & workflows** holds agents and workflows.

An agent has a role, a model, instructions, tools, a turn limit and default skills.
**Planners and reviewers are always read-only**, whatever tools they list. Start from a
template or see [adding an agent](adding-an-agent.md).

A workflow is a graph of up to 8 steps. Each step is an agent with a job; a connection from A
to B means B starts after A and receives its result. Connections cannot form a loop. Steps
that do not depend on each other run at the same time
(`AGENTFORGE_MAX_PARALLEL_AGENTS`, default 3). With delegation on, an agent can hand a
subtask to an agent later in the flow. One workflow is the default for team tasks.

To try ready-made ones, install an [example package](../../examples/README.md).

## 5. Agree on a spec first

For larger work, **Specs** settles what to build before anyone builds it. Describe the need, answer
the questions, and have the spec and its plan written; not sure yet, try a throwaway prototype
first. The spec is a file committed to the workspace, so the folder must be a git repository.
An owner approves it or asks for changes. Then press **Start the work** for one team task, or start
the planned tasks one by one under **Tasks** ([projects](projects.md)).

## 6. Chat

**Chat** is a conversation with a connected model. It has no tools and changes nothing in
your folders. Replies stream as they are written; a stopped or failed reply is not saved.
**Make it a task** turns a message into a new task.

## Where to go next

- [Memory](memory.md): what agents learn about a workspace, and confirming it.
- [MCP servers](mcp.md) for more tools, and [projects](projects.md) to share a server.
