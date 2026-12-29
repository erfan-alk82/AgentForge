"""Tool definition shared by the core and integration tool sets."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from agentforge.agent.errors import WorkspaceError
from agentforge.providers import ToolSpec

if TYPE_CHECKING:
    from agentforge.agent.workspace import Workspace

Handler = Callable[["Workspace", dict[str, Any]], Awaitable[str]]
Preview = Callable[["Workspace", dict[str, Any]], Awaitable[str | None]]
# Recorded decisions about a workspace path: [{"id", "title", "body"}] (memory/tools.py).
DecisionLookup = Callable[[str], Awaitable[list[dict[str, str]]]]
# Warnings about changing a workspace path, shown with the approval (projectmem.py).
WarningLookup = Callable[[str], Awaitable[list[str]]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    requires_approval: bool
    handler: Handler
    # Shown to the user before approval (e.g. a diff). Must not change anything.
    preview: Preview | None = None
    # Integration that must be connected for this tool to be offered (None = always).
    integration: str | None = None
    # MCP tools only: the user set this tool to run without asking.
    auto_approve: bool = False
    # A person is asked every time, whatever the permissions and rules say.
    always_ask: bool = False
    # MCP tools only: the user marked this tool read-only, so planners and reviewers get it.
    read_only: bool = False
    # Carried out on a device runner, whose shell and folders the server cannot see.
    remote: bool = False
    # What the connected repository allows for this call: "off", "ask", "allowed" or None (no
    # rule). "off" refuses it, "ask" asks even where permissions would not.
    gate: Callable[[Workspace, dict[str, Any]], Awaitable[str | None]] | None = None

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, self.parameters)


def string_arg(args: dict[str, Any], name: str, *, default: str | None = None) -> str:
    if "_invalid_json" in args:
        raise WorkspaceError("Tool arguments were not valid JSON.")
    value = args.get(name, default)
    if not isinstance(value, str):
        raise WorkspaceError(f"Argument '{name}' must be a string.")
    return value
