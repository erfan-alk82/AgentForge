# Approvals

Agents ask before they change files or run commands (and before MCP tools set to
**ask**). Until you decide, the task waits.

You can decide in two places:

- **In the task:** the approval gate in the timeline, under the change it asks about.
- **In the approval inbox** (**Approvals** in the sidebar, or the "needs approval" badge in
  the header): every pending request across all tasks, oldest first.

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
