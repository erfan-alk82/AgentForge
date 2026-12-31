# Recovering a task

The task and Approvals inbox use the same saved-progress flag. The continuation
preview checks the workspace again before submission. A pause alone does not
guarantee that a saved checkpoint is available.

| State | Action |
| --- | --- |
| Running | Pause after the current step, or Stop |
| Waiting for approval | Review the pending action in the timeline or inbox |
| Manual pause | Continue when ready |
| Outage or quota | Wait for recovery or select another model |
| Authentication or budget | Fix credentials or budget, or choose another available provider |
| Step limit | Review the work and adjust the step limit if needed |
| Cancelled or failed with a checkpoint | Continue manually from the task |
| No checkpoint or a device runner | Run again as a new task |
| Completed | Follow up or start another run |

Stopping a paused run cancels automatic retries. If progress is still saved,
manual continuation remains available. A changed folder requires review.
