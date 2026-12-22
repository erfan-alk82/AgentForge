"""The project's own test and lint commands, which work has to pass (ADR 0026)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from agentforge.agent.tool_base import Tool
from agentforge.providers import ToolCall

# How often an agent gets the failure back to fix before the task fails.
MAX_FIX_ROUNDS = 2
# Publishing by shell. A safety net for the usual spellings, not a boundary.
PUBLISH_COMMAND = re.compile(r"\bgit\b[^|;&]*\bpush\b|\bgh\s+pr\s+create\b", re.IGNORECASE)
PUBLISH_TOOL = re.compile(r"git_push|create_pull_request")


class VerificationError(Exception):
    """The checks still fail, so the work isn't done."""


@dataclass(frozen=True)
class Checks:
    # (label, command), in the order they run.
    commands: tuple[tuple[str, str], ...]
    # run_command as this run carries it out: here, or on a runner's device.
    tool: Tool


def publishes(tool: Tool, call: ToolCall) -> bool:
    """Whether a call would put work in front of others: a push or a pull request."""
    if tool.name == "run_command":
        command = call.arguments.get("command")
        return isinstance(command, str) and bool(PUBLISH_COMMAND.search(command))
    return bool(PUBLISH_TOOL.search(tool.name))
