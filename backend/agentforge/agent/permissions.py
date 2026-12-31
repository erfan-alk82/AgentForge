"""What agents may do without asking, per task or by default.

Three kinds of actions change something: file changes (write_file,
edit_file), shell commands (run_command) and GitHub actions. Each is one of:

- "ask"  (default): every action waits for the user's approval;
- "auto": actions run without asking. Commands run that way only when they are
  understood and harmless (shell_guard.py, ADR 0030); all others still ask;
- "off":  the tools are not offered at all.

A project's deny rules refuse commands in every mode; its allow rules can spare the question
on "auto" for commands that were read completely (policy.py, ADR 0034).

Reading is always allowed. Planners and reviewers stay read-only regardless.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from agentforge.agent.checks import PUBLISH_COMMAND
from agentforge.agent.policy import allowed_by, denied_by
from agentforge.agent.shell_guard import (
    POWERSHELL,
    SH,
    Review,
    is_protected_name,
    review,
)
from agentforge.agent.tool_base import Tool
from agentforge.models import CommandRule, Permissions

# Commands that always ask, even in "auto" mode: destructive or hard to undo. This also
# covers the project's own checks and flags skills. A safety net, not a boundary.
RISKY_COMMAND = re.compile(
    r"""
      \brm\s+(-\w*\s+)*-\w*[rf]      # rm -rf, rm -r, rm -f
    | \brm\b.*\s--(recursive|force)\b
    | \bfind\b.*\s-delete\b
    | \b(rmdir|rd)\s+/s | \bdel\s+/[sfq]  # Windows recursive deletes
    | \b(Remove-Item|ri)\b.*-Recurse
    | \s-(e|enc|EncodedCommand)\s+[A-Za-z0-9+/=]{8,}
    | \bgit\s+checkout\s+--\s
    | \bformat\s+[a-z]: | \bmkfs | \bdd\s+if=
    | \bshutdown\b | \breboot\b | \bsudo\b | \bchmod\s+-R\b | \bchown\s+-R\b
    | \bgit\s+push\b.*(--force|-f\b) | \bgit\s+reset\s+--hard | \bgit\s+clean\s+-\w*f
    | \b(curl|wget|iwr|Invoke-WebRequest)\b[^|]*\|\s*(ba|z)?sh\b | \|\s*iex\b
    | >\s*/dev/sd
    | \bgit\s+push\b.*(--delete|--mirror)\b
    | \bgit\s+stash\s+(drop|clear)\b
    | \bgit\s+restore\b
    | \bshred\b | \btruncate\s+-s | \bdiskpart\b
    | \b(Format-Volume|Clear-Disk|Stop-Computer|Restart-Computer)\b
    | (?-i:\bgit\s+branch\b.*\s-D\b)
    """,
    re.IGNORECASE | re.VERBOSE,
)


def category(tool: Tool) -> str | None:
    """'files', 'commands' or 'github' for tools that change something; None for reads."""
    if not tool.requires_approval:
        return None
    if tool.integration == "mcp":
        return "mcp"  # per-tool modes set on the MCP server (see mcp_service.py)
    if tool.integration == "github":
        return "github"
    if tool.name == "run_command":
        return "commands"
    return "files"


def allowed(tools: Iterable[Tool], permissions: Permissions) -> tuple[Tool, ...]:
    """Drop the tools whose kind of action is switched off."""
    return tuple(
        t for t in tools if (c := category(t)) in (None, "mcp") or getattr(permissions, c) != "off"
    )


def is_risky(arguments: dict[str, Any]) -> bool:
    command = arguments.get("command")
    return isinstance(command, str) and bool(RISKY_COMMAND.search(command))


def is_protected_path(root: Path, raw: object) -> bool:
    """Whether a file path, once resolved, is inside a folder that can execute code."""
    if not isinstance(raw, str):
        return False
    resolved = (root / raw).resolve()
    if not resolved.is_relative_to(root):
        return False  # refused by the workspace itself
    return any(is_protected_name(part) for part in resolved.relative_to(root).parts)


def review_command(tool: Tool, arguments: dict[str, Any], root: Path) -> Review:
    """Read a run_command call for the shell that will run it."""
    command = arguments.get("command")
    if not isinstance(command, str):
        return Review("no command")
    local = POWERSHELL if sys.platform == "win32" else SH
    # A device runner may use either shell, so both have to agree.
    shells = (SH, POWERSHELL) if tool.remote else (local,)
    reviews = [review(command, root, shell, remote=tool.remote) for shell in shells]

    def joined(name: str) -> tuple[str, ...]:
        return tuple(dict.fromkeys(item for r in reviews for item in getattr(r, name)))

    return Review(
        next((r.reason for r in reviews if r.reason), None),
        joined("changes"),
        any(r.publishes for r in reviews),
        joined("segments"),
        joined("needs"),
        any(r.allowable for r in reviews) and all(r.allowable or not r.reason for r in reviews),
        any(r.removes for r in reviews),
        joined("folders"),
    )


def _folders(found: Review, root: Path) -> list[str]:
    return [(root / folder).as_posix() for folder in found.folders]


def refusing_rule(
    tool: Tool, arguments: dict[str, Any], root: Path, rules: Sequence[CommandRule]
) -> CommandRule | None:
    """The project's deny rule that forbids this call, if any. It applies in every mode."""
    command = arguments.get("command")
    if category(tool) != "commands" or not isinstance(command, str) or not rules:
        return None
    found = review_command(tool, arguments, root)
    return denied_by(rules, command, found.segments, _folders(found, root))


def changed_paths(tool: Tool | None, arguments: dict[str, Any], root: Path) -> list[str]:
    """The files a call would change, as far as that can be told before running it."""
    if tool is None:
        return []
    kind = category(tool)
    if kind == "commands":
        return list(review_command(tool, arguments, root).changes)
    path = arguments.get("path")
    return [path] if kind == "files" and isinstance(path, str) else []


def needs_approval(
    tool: Tool,
    arguments: dict[str, Any],
    permissions: Permissions | None,
    root: Path | None = None,
    *,
    configured: bool = False,
    rules: Sequence[CommandRule] = (),
) -> bool:
    """`root` is the workspace a command runs in; `configured` marks the project's own checks."""
    found = approval(tool, arguments, permissions, root, configured=configured, rules=rules)
    return found == "ask"


def approval(
    tool: Tool,
    arguments: dict[str, Any],
    permissions: Permissions | None,
    root: Path | None = None,
    *,
    configured: bool = False,
    rules: Sequence[CommandRule] = (),
) -> str:
    """Returns "ask" (a person), "auto", or "rule" when an allow rule spares the question."""
    return approval_decision(
        tool, arguments, permissions, root, configured=configured, rules=rules
    )[0]


def approval_decision(
    tool: Tool,
    arguments: dict[str, Any],
    permissions: Permissions | None,
    root: Path | None = None,
    *,
    configured: bool = False,
    rules: Sequence[CommandRule] = (),
) -> tuple[str, str | None]:
    """Return the mode and a user-facing explanation without repeating tool inputs."""
    if tool.always_ask:
        return "ask", "This tool always requires confirmation."
    kind = category(tool)
    if kind is None:
        return "auto", None
    if kind == "mcp":
        if tool.auto_approve:
            return "auto", None
        return "ask", "This MCP tool is set to Ask in Integrations."
    if permissions is None or getattr(permissions, kind) != "auto":
        label = {"files": "File changes", "commands": "Commands", "github": "GitHub actions"}[kind]
        return "ask", f"{label} require approval for this task."
    if kind != "commands":
        return "auto", None
    if is_risky(arguments):
        return "ask", "This command may be destructive or hard to undo."
    # A project owner wrote the test and lint commands, so they are not second-guessed.
    if configured:
        return "auto", None
    if root is None:
        return "ask", "The workspace is unavailable for command review."
    found = review_command(tool, arguments, root)
    by_rule = False
    if found.reason is not None:
        by_rule = (
            found.allowable
            and not (found.removes and permissions.files != "auto")
            and not (permissions.github != "auto" and PUBLISH_COMMAND.search(arguments["command"]))
            and allowed_by(rules, found.needs, _folders(found, root))
        )
        if not by_rule:
            return "ask", "This command falls outside the workspace's automatic command rules."
    if found.changes and permissions.files != "auto":
        return "ask", "This command changes files and file changes are not set to Auto."
    if found.publishes and permissions.github != "auto":
        return "ask", "This command publishes changes and GitHub actions are not set to Auto."
    return ("rule" if by_rule else "auto"), None


_STRICTNESS = {"off": 0, "ask": 1, "auto": 2}


def strictest(first: Permissions, second: Permissions) -> Permissions:
    """For each kind of action, the more cautious of the two."""
    return Permissions(
        **{
            kind: min(mode, getattr(second, kind), key=_STRICTNESS.__getitem__)
            for kind, mode in first.model_dump().items()
        }
    )
