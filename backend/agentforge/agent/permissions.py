"""What agents may do without asking, per task or by default.

Three kinds of actions change something: file changes (write_file,
edit_file), shell commands (run_command) and GitHub actions. Each is one of:

- "ask"  (default): every action waits for the user's approval;
- "auto": actions run without asking. Commands run that way only when they are
  understood and harmless (shell_guard.py, ADR 0030); all others still ask;
- "off":  the tools are not offered at all.

Reading is always allowed. Planners and reviewers stay read-only regardless.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agentforge.agent.shell_guard import (
    POWERSHELL,
    SH,
    Review,
    is_protected_name,
    review,
)
from agentforge.agent.tool_base import Tool
from agentforge.models import Permissions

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
    return Review(
        next((r.reason for r in reviews if r.reason), None),
        tuple(dict.fromkeys(path for r in reviews for path in r.changes)),
        any(r.publishes for r in reviews),
    )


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
) -> bool:
    """`root` is the workspace a command runs in; `configured` marks the project's own checks."""
    kind = category(tool)
    if kind is None:
        return False
    if kind == "mcp":
        return not tool.auto_approve
    if permissions is None or getattr(permissions, kind) != "auto":
        return True
    if kind != "commands":
        return False
    if is_risky(arguments):
        return True
    # A project owner wrote the test and lint commands, so they are not second-guessed.
    if configured:
        return False
    if root is None:
        return True
    found = review_command(tool, arguments, root)
    return (
        found.reason is not None
        or (bool(found.changes) and permissions.files != "auto")
        or (found.publishes and permissions.github != "auto")
    )


_STRICTNESS = {"off": 0, "ask": 1, "auto": 2}


def strictest(first: Permissions, second: Permissions) -> Permissions:
    """For each kind of action, the more cautious of the two."""
    return Permissions(
        **{
            kind: min(mode, getattr(second, kind), key=_STRICTNESS.__getitem__)
            for kind, mode in first.model_dump().items()
        }
    )
