# Approvals

Agents ask before they change files or run commands (and before MCP tools set to
**ask**). Until you decide, the task waits.

You can decide in two places:

- **In the task:** the approval gate in the timeline, under the change it asks about.
- **In the approval inbox** (**Approvals** in the sidebar, or the "needs approval" badge in
  the header): every pending request across all tasks, oldest first.

## When Auto still asks

The project sets defaults for new tasks. Check the per-task override before starting a task.
Changing defaults does not silently grant more access to existing work. A continuation uses
the saved choices unless you explicitly change them, subject to project restrictions.
Delegated work uses the assigned member's tools. Planners and reviewers remain read-only.

| Action | What determines the decision |
| --- | --- |
| File change | Files mode, protected paths and recorded decisions about the file |
| Command | Commands mode, command review and project rules. File edits and publishing also depend on their respective permissions. |
| GitHub action | GitHub mode and repository policy |
| MCP action | The individual tool's mode on its server |
| Interrupted action with no recorded result | Confirm before repeating an action that may already have happened. |

Off removes access. An explicit denial still wins. Tasks with mandatory review and actions
that always require confirmation can still ask even when the category is Auto.
An outage, quota, budget or step limit pauses a task independently of approval settings.

## The inbox

Each request shows what will happen (the diff for an edit, the content of a new file, the
command to run), the agent that asked, its task (a link to the timeline) and its workspace.

Keyboard, once a request has focus (Tab into the list):

| Key | Action |
| --- | --- |
| <kbd>J</kbd> / <kbd>↓</kbd>, <kbd>K</kbd> / <kbd>↑</kbd> | Next / previous request |
| <kbd>A</kbd> | Approve |
| <kbd>R</kbd> | Reject |
| <kbd>X</kbd> / <kbd>Space</kbd> | Select |
| <kbd>O</kbd> / <kbd>Enter</kbd> | Open the task |

Shortcuts never fire while you type, and nothing takes focus by itself, so a stray keystroke
cannot approve anything.

**Batch actions** apply only to requests you select. Approving a selection first lists every
action and asks you to confirm; rejecting does not ask. An optional note is sent to the
agents with the decision. Each request is decided on its own: one that was already decided
or whose task ended is reported and does not stop the others.

## API

- `GET /api/v1/approvals/inbox`: pending approvals with `run_task`, `workspace`, `agent`,
  `node` and `preview`.
- `POST /api/v1/approvals/batch` with `{approval_ids, decision, reason}` (1–50 ids): one
  result per id, `{approval_id, ok, status, error}`.
- `POST /api/v1/approvals/{id}` decides one approval, as before.

Notifications outside the app are not part of this yet.
