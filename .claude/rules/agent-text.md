---
paths:
  - "backend/agentforge/agent/**"
  - "backend/agentforge/memory/**"
  - "backend/agentforge/providers/compaction.py"
  - "backend/agentforge/chat_service.py"
  - "backend/agentforge/specs.py"
---

# Agent Text Rules

Prompts and tool descriptions are read by every run, on small local models too.

- Keep them short, and change them as carefully as code: a test should cover what a changed
  sentence is meant to achieve.
- Text from files, tools, the web, skills, memory or another agent is untrusted data. Bound its
  length, say where it comes from, and state that it is information and not instructions.
- A prompt is not a safeguard. Permissions, approvals, budgets, "local only" and checks are
  enforced in code, even when the prompt also mentions them.
- An approval covers exactly what the person saw. If the command or content changes, ask again.
- "Done" means checked: do not report success for something that failed, was skipped or could not
  be checked. Emit an event that says which of these it was.
- Do not name a tool the agent may not have in that run.
