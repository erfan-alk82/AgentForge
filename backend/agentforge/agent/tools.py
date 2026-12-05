"""Agent tool catalogue. Authorization is decided here, never by the model."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from agentforge.agent.workspace import Workspace, WorkspaceError, shell_name
from agentforge.providers import ToolSpec

MAX_COMMAND_CHARS = 4000
MAX_WRITE_CHARS = 1_000_000

Handler = Callable[[Workspace, dict[str, Any]], Awaitable[str]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    requires_approval: bool
    handler: Handler

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, self.parameters)


def _string_arg(args: dict[str, Any], name: str, *, default: str | None = None) -> str:
    if "_invalid_json" in args:
        raise WorkspaceError("Tool arguments were not valid JSON.")
    value = args.get(name, default)
    if not isinstance(value, str):
        raise WorkspaceError(f"Argument '{name}' must be a string.")
    return value


async def _list_directory(ws: Workspace, args: dict[str, Any]) -> str:
    return await ws.list_directory(_string_arg(args, "path", default="."))


async def _read_file(ws: Workspace, args: dict[str, Any]) -> str:
    return await ws.read_file(_string_arg(args, "path"))


async def _write_file(ws: Workspace, args: dict[str, Any]) -> str:
    content = _string_arg(args, "content")
    if len(content) > MAX_WRITE_CHARS:
        raise WorkspaceError(f"Content exceeds {MAX_WRITE_CHARS} characters.")
    return await ws.write_file(_string_arg(args, "path"), content)


async def _run_command(ws: Workspace, args: dict[str, Any]) -> str:
    command = _string_arg(args, "command").strip()
    if not command:
        raise WorkspaceError("Command is empty.")
    if len(command) > MAX_COMMAND_CHARS:
        raise WorkspaceError(f"Command exceeds {MAX_COMMAND_CHARS} characters.")
    result = await ws.run_command(command)
    if result.timed_out:
        return f"Command timed out and was stopped.\n{result.output}".rstrip()
    return f"Exit code: {result.exit_code}\n{result.output or '(no output)'}"


def _path_schema(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="list_directory",
        description="List files and folders in a workspace directory.",
        parameters={
            "type": "object",
            "properties": {
                "path": _path_schema("Directory relative to the workspace. Default '.'")
            },
        },
        requires_approval=False,
        handler=_list_directory,
    ),
    Tool(
        name="read_file",
        description="Read a UTF-8 text file from the workspace.",
        parameters={
            "type": "object",
            "properties": {"path": _path_schema("File path relative to the workspace.")},
            "required": ["path"],
        },
        requires_approval=False,
        handler=_read_file,
    ),
    Tool(
        name="write_file",
        description=(
            "Create or overwrite a UTF-8 text file in the workspace. Parent folders are created. "
            "The user must approve each write."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": _path_schema("File path relative to the workspace."),
                "content": {"type": "string", "description": "Full new file content."},
            },
            "required": ["path", "content"],
        },
        requires_approval=True,
        handler=_write_file,
    ),
    Tool(
        name="run_command",
        description=(
            f"Run a shell command ({shell_name()}) with the workspace as the working directory. "
            "Non-interactive; it is stopped after a timeout. The user must approve each command."
        ),
        parameters={
            "type": "object",
            "properties": {"command": {"type": "string", "description": "The command line."}},
            "required": ["command"],
        },
        requires_approval=True,
        handler=_run_command,
    ),
)

TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}
