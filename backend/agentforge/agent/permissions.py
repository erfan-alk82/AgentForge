"""What agents may do without asking, per task or by default.

Three kinds of actions change something: file changes (write_file,
edit_file), shell commands (run_command) and GitHub actions. Each is one of:

- "ask"  (default): every action waits for the user's approval;
- "auto": actions run without asking, except risky commands, which still ask;
- "off":  the tools are not offered at all.

Reading is always allowed. Planners and reviewers stay read-only regardless.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from agentforge.agent.tool_base import Tool
from agentforge.models import Permissions

# Commands that always ask, even in "auto" mode: destructive or hard to undo.
RISKY_COMMAND = re.compile(
    r"""
      \brm\s+(-\w*\s+)*-\w*[rf]      # rm -rf, rm -r, rm -f
    | \brmdir\s+/s | \bdel\s+/[sfq]  # Windows recursive deletes
    | \bRemove-Item\b.*-Recurse
    | \bformat\s+[a-z]: | \bmkfs | \bdd\s+if=
    | \bshutdown\b | \breboot\b | \bsudo\b | \bchmod\s+-R\b | \bchown\s+-R\b
    | \bgit\s+push\b.*(--force|-f\b) | \bgit\s+reset\s+--hard | \bgit\s+clean\s+-\w*f
    | \b(curl|wget|iwr|Invoke-WebRequest)\b[^|]*\|\s*(ba|z)?sh\b | \|\s*iex\b
    | >\s*/dev/sd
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


def needs_approval(tool: Tool, arguments: dict[str, Any], permissions: Permissions | None) -> bool:
    kind = category(tool)
    if kind is None:
        return False
    if kind == "mcp":
        return not tool.auto_approve
    if permissions is None or getattr(permissions, kind) != "auto":
        return True
    return kind == "commands" and is_risky(arguments)
