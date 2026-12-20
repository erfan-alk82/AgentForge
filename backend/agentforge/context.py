"""Carry context between runs: continue a task, or attach earlier runs to a new one.

Context is a compact, labelled text block built from earlier runs' task and
outcome. It is passed to the agents as background, clearly separated from the
current task, and bounded so it cannot crowd out the model's context window.
"""

from __future__ import annotations

from agentforge.errors import AppError
from agentforge.models import RunRecord
from agentforge.storage_contract import StorageBackend

MAX_CONTEXT_RUNS = 5
MAX_OUTCOME_CHARS = 1500


async def load_context_runs(storage: StorageBackend, run_ids: list[str]) -> list[RunRecord]:
    if len(run_ids) > MAX_CONTEXT_RUNS:
        raise AppError("too_much_context", f"Attach at most {MAX_CONTEXT_RUNS} earlier runs.")
    runs = []
    for run_id in dict.fromkeys(run_ids):  # de-duplicate, keep order
        run = await storage.get_run(run_id)
        if run is None:
            raise AppError("context_run_not_found", f"Run {run_id} does not exist.", 404)
        if not run.status.is_terminal:
            raise AppError("context_run_active", "Only finished runs can be used as context.")
        runs.append(run)
    return runs


def build_context(runs: list[RunRecord], *, continues: RunRecord | None) -> str:
    """Text block given to the agents before the current task."""
    if not runs:
        return ""
    lines = ["Context from earlier tasks (background; the current task takes priority):"]
    for run in runs:
        marker = " (you are continuing this task)" if continues and run.id == continues.id else ""
        outcome = run.result or run.error or "(no result recorded)"
        if len(outcome) > MAX_OUTCOME_CHARS:
            outcome = outcome[:MAX_OUTCOME_CHARS] + "…"
        lines.append(
            f"- Task{marker}: {run.task}\n  Status: {run.status.value}\n  Outcome: {outcome}"
        )
    return "\n".join(lines)
