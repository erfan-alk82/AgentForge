"""Agent tool catalogue. Authorization is decided here, never by the model."""

from __future__ import annotations

import re
from typing import Any

from agentforge.agent.github_tools import GITHUB_TOOLS
from agentforge.agent.search import SearchQuery
from agentforge.agent.tool_base import Tool
from agentforge.agent.tool_base import string_arg as _string_arg
from agentforge.agent.workspace import Workspace, WorkspaceError, shell_name

__all__ = ["CORE_TOOLS", "TOOLS", "TOOLS_BY_NAME", "Tool", "available_tools"]

MAX_COMMAND_CHARS = 4000
MAX_WRITE_CHARS = 1_000_000
SEARCH_MAX_MATCHES = 100
FIND_MAX_RESULTS = 200


async def _list_directory(ws: Workspace, args: dict[str, Any]) -> str:
    return await ws.list_directory(_string_arg(args, "path", default="."))


async def _read_file(ws: Workspace, args: dict[str, Any]) -> str:
    return await ws.read_file(_string_arg(args, "path"))


async def _write_file(ws: Workspace, args: dict[str, Any]) -> str:
    content = _string_arg(args, "content")
    if len(content) > MAX_WRITE_CHARS:
        raise WorkspaceError(f"Content exceeds {MAX_WRITE_CHARS} characters.")
    return await ws.write_file(_string_arg(args, "path"), content)


async def _preview_write(ws: Workspace, args: dict[str, Any]) -> str | None:
    return await ws.preview_write(_string_arg(args, "path"), _string_arg(args, "content"))


def _edit_args(args: dict[str, Any]) -> tuple[str, str, str]:
    return (
        _string_arg(args, "path"),
        _string_arg(args, "old_text"),
        _string_arg(args, "new_text"),
    )


async def _edit_file(ws: Workspace, args: dict[str, Any]) -> str:
    return await ws.edit_file(*_edit_args(args))


async def _preview_edit(ws: Workspace, args: dict[str, Any]) -> str | None:
    return await ws.preview_edit(*_edit_args(args))


async def _find_files(ws: Workspace, args: dict[str, Any]) -> str:
    pattern = _string_arg(args, "pattern").strip()
    if not pattern:
        raise WorkspaceError("Give a file name pattern such as *.py or a part of a path.")
    found = await ws.find_files(pattern, FIND_MAX_RESULTS)
    if not found.paths:
        return "No files match."
    more = (
        f"\n… more than {FIND_MAX_RESULTS} files match; narrow the pattern."
        if found.truncated
        else ""
    )
    return "\n".join(found.paths) + more


async def _search_files(ws: Workspace, args: dict[str, Any]) -> str:
    glob = args.get("glob")
    query = SearchQuery(
        pattern=_string_arg(args, "pattern"),
        is_regex=bool(args.get("regex", False)),
        case_sensitive=bool(args.get("case_sensitive", False)),
        glob=glob if isinstance(glob, str) and glob else None,
        max_matches=SEARCH_MAX_MATCHES,
    )
    result = await ws.search(query)
    if not result.matches:
        return "No matches."
    lines = [f"{m.path}:{m.line}: {m.text}" for m in result.matches]
    files = len({m.path for m in result.matches})
    summary = f"{len(result.matches)} matches in {files} files."
    if result.truncated:
        summary += f" Stopped at {SEARCH_MAX_MATCHES}; narrow the pattern or use glob."
    return ws.truncate("\n".join([*lines, summary]))


# A plain `git push`, with git's own options before it. Not a fence against a disguised one:
# every command still goes through approval.
GIT_PUSH = re.compile(
    r"""\bgit(?:\.exe)?(?:\s+(?:-[Cc]\s+(?:[^\s"]|"[^"]*")+|--?[\w-]+(?:=\S+)?))*\s+push\b"""
)


async def _run_command(ws: Workspace, args: dict[str, Any]) -> str:
    command = _string_arg(args, "command").strip()
    if not command:
        raise WorkspaceError("Command is empty.")
    if len(command) > MAX_COMMAND_CHARS:
        raise WorkspaceError(f"Command exceeds {MAX_COMMAND_CHARS} characters.")
    connected = getattr(ws, "repos", None)
    if connected is not None and connected.repos and GIT_PUSH.search(command):
        # The repository's push rules, the base branch above all, live in git_push.
        raise WorkspaceError("Push with the git_push tool, which follows the repository's rules.")
    result = await ws.run_command(command)
    if result.timed_out:
        return f"Command timed out and was stopped.\n{result.output}".rstrip()
    return f"Exit code: {result.exit_code}\n{result.output or '(no output)'}"


def _path_schema(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}


CORE_TOOLS: tuple[Tool, ...] = (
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
        name="find_files",
        description=(
            "Find files anywhere in the workspace by name. A pattern with * or ? matches file "
            "names (e.g. *.py, test_*); other text matches part of the path (e.g. src/api). "
            "Case-insensitive. Returns relative paths, sorted. Skips .git, node_modules, "
            "virtualenvs and build output."
        ),
        parameters={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Name wildcard or path fragment."}
            },
            "required": ["pattern"],
        },
        requires_approval=False,
        handler=_find_files,
    ),
    Tool(
        name="search_files",
        description=(
            "Search text across all files in the workspace and return matching lines as "
            "path:line: text. Skips .git, node_modules, virtualenvs, build output and binary "
            "files. Use this to find where something is defined or used before reading files."
        ),
        parameters={
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Text to find (literal by default)."},
                "regex": {"type": "boolean", "description": "Treat pattern as a regex."},
                "case_sensitive": {"type": "boolean", "description": "Default false."},
                "glob": {
                    "type": "string",
                    "description": "Only file names matching this, e.g. '*.py'. Supports * and ?.",
                },
            },
            "required": ["pattern"],
        },
        requires_approval=False,
        handler=_search_files,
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
        preview=_preview_write,
    ),
    Tool(
        name="edit_file",
        description=(
            "Change part of an existing text file by replacing old_text with new_text. "
            "old_text must match the file exactly once, including whitespace; include a few "
            "surrounding lines to make it unique. Prefer this over write_file for changes to "
            "existing files. The user must approve each edit."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": _path_schema("File path relative to the workspace."),
                "old_text": {"type": "string", "description": "Exact text to replace."},
                "new_text": {"type": "string", "description": "Replacement text."},
            },
            "required": ["path", "old_text", "new_text"],
        },
        requires_approval=True,
        handler=_edit_file,
        preview=_preview_edit,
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

# The full catalogue; integration tools are filtered out when not connected.
TOOLS: tuple[Tool, ...] = (*CORE_TOOLS, *GITHUB_TOOLS)
TOOLS_BY_NAME = {tool.name: tool for tool in TOOLS}


def available_tools(tools: tuple[Tool, ...], connected: frozenset[str]) -> tuple[Tool, ...]:
    return tuple(t for t in tools if t.integration is None or t.integration in connected)
