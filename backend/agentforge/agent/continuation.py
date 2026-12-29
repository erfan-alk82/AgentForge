"""What a stopped task needs to continue (ADR 0049): why it stopped, and whether its
folder changed since."""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from agentforge.agent.search import SKIP_DIRS
from agentforge.models import Permissions, RunEvent, RunRecord, RunStatus

# Beyond this the folder is not compared; storing and diffing it would cost too much.
MAX_FILES = 5000
MAX_CHANGED_SHOWN = 50

SUGGESTIONS = {
    "provider_quota": "Continue with another model, or wait for the quota to reset.",
    "provider_rate_limited": "Wait a little, or continue with another model.",
    "provider_auth": "Fix the provider's API key, or continue with another provider.",
    "provider_billing": "Add credit at the provider, or continue with another one.",
    "provider_not_found": "Check the model name and base URL, or pick another model.",
    "provider_context": "Continue with a model that has a larger context.",
    "provider_timeout": "Try again, or continue with another model.",
    "provider_unreachable": "Check that the provider is running, or continue with another one.",
    "provider_circuit_open": "The provider keeps failing; continue with another one.",
    "provider_http_error": "Try again, or continue with another model.",
    "provider_bad_response": "Try again, or continue with another model.",
    "budget_exceeded": "Raise the budget, or continue with a cheaper model.",
    "step_limit": "Continue with a higher step limit.",
    "check_failed": "Add an instruction about the failed check, then continue.",
    "interrupted": "Continue: the agent that was working starts its turn again.",
    "cancelled": "Continue when you are ready.",
    "paused_by_person": "Continue when you are ready.",
}
DEFAULT_SUGGESTION = "Continue, or try another model."

EARLIER_ATTEMPT = (
    "An earlier attempt at this task stopped part-way ({reason}). Its changes may already be "
    "in the folder: look before you change, run or create anything again."
)


@dataclass(frozen=True)
class Overrides:
    """What the person changed when continuing."""

    provider_id: str | None = None  # the new default model, when every agent switches
    nodes: frozenset[str] | None = None  # whose step limit changes; None: all
    max_steps: int | None = None
    instruction: str = ""
    permissions: Permissions | None = None
    accept_changes: bool = False
    # Shown in the timeline, e.g. {"provider_name": ..., "model": ...}.
    changes: dict[str, object] = field(default_factory=dict)


def suggestion(code: str | None) -> str | None:
    if code is None:
        return None
    return SUGGESTIONS.get(code, DEFAULT_SUGGESTION)


def fingerprint(root: Path) -> dict[str, str] | None:
    """Size and time of every file, or None when the folder is too large to compare."""
    found: dict[str, str] = {}
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            path = Path(folder, name)
            try:
                stat = path.lstat()
            except OSError:
                continue
            found[path.relative_to(root).as_posix()] = f"{stat.st_size}:{stat.st_mtime_ns}"
            if len(found) > MAX_FILES:
                return None
    return found


def changed_files(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(
        name for name in before.keys() | after.keys() if before.get(name) != after.get(name)
    )


def unfinished_nodes(events: Iterable[RunEvent], finished: Iterable[str]) -> list[str]:
    """Nodes that started working and have no finished result: where the task stopped."""
    done = set(finished)
    started: list[str] = []
    for event in events:
        node = event.data.get("node")
        if event.type == "agent.started" and node and node not in done and node not in started:
            if not event.data.get("delegated_by"):
                started.append(str(node))
    return started


def stopped_reason(run: RunRecord) -> str:
    if run.status is RunStatus.CANCELLED:
        return "it was cancelled"
    return run.error or "it failed"
