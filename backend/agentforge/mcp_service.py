"""MCP servers: configuration, tool discovery and per-run tool kits.

Permissions are explicit at every level (see docs/guides/mcp.md):
- a server runs only when it is enabled;
- each discovered tool starts "off"; the user sets it to "ask" or "auto";
- "ask" tools wait for approval like file changes; "auto" tools run without
  asking; executors get every enabled MCP tool, planners and reviewers only
  the ones the user also marked "read-only";
- "{workspace}" in a server's arguments or environment values becomes the task's
  folder, and such a server is started in that folder;
- environment values (tokens) are stored like API keys: never returned to the
  browser, never placed in prompts, and scrubbed from error messages.
"""

from __future__ import annotations

import asyncio
import re
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.tool_base import Tool
from agentforge.errors import AppError, NotFoundError
from agentforge.mcp_client import CALL_TIMEOUT_S, McpClient, McpError
from agentforge.models import McpServerRecord, McpToolMode, McpToolRecord, utcnow
from agentforge.storage_contract import StorageBackend

ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
TOOL_NAME_CHARS = re.compile(r"[^A-Za-z0-9_-]+")
MAX_TOOL_NAME = 64
MAX_ERROR_CHARS = 300
WORKSPACE_PLACEHOLDER = "{workspace}"


def uses_workspace(server: McpServerRecord) -> bool:
    values = [*server.args, *server.env.values()]
    return any(WORKSPACE_PLACEHOLDER in value for value in values)


def client_for(server: McpServerRecord, workspace: Path) -> McpClient:
    """A client for `server`, with "{workspace}" resolved to `workspace`."""
    if not uses_workspace(server):
        return McpClient(server.command, server.args, server.env)

    def fill(value: str) -> str:
        return value.replace(WORKSPACE_PLACEHOLDER, str(workspace))

    return McpClient(
        server.command,
        [fill(arg) for arg in server.args],
        {name: fill(value) for name, value in server.env.items()},
        cwd=str(workspace),
    )


def secrets_of(server: McpServerRecord, workspace: Path | None = None) -> list[str]:
    """Values to scrub from messages. A value that is only the placeholder is not a secret."""
    values = [v for v in server.env.values() if v != WORKSPACE_PLACEHOLDER]
    if workspace is not None:
        values += [v.replace(WORKSPACE_PLACEHOLDER, str(workspace)) for v in values]
    return values


@dataclass(frozen=True)
class McpServerInput:
    name: str
    command: str
    args: list[str]
    # Name -> value; None keeps the stored value (values are never sent back).
    env: dict[str, str | None]
    enabled: bool = True
    # None keeps the stored choice.
    record_outcomes: bool | None = None


def scrub(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text[:MAX_ERROR_CHARS]


def tool_name(server: str, tool: str) -> str:
    """A provider-safe tool name: mcp_<server>_<tool>, letters, digits, _ and -."""
    raw = f"mcp_{server}_{tool}"
    return TOOL_NAME_CHARS.sub("_", raw).strip("_")[:MAX_TOOL_NAME]


class McpService:
    def __init__(self, storage: StorageBackend) -> None:
        self._storage = storage

    async def list(self) -> list[McpServerRecord]:
        return await self._storage.list_mcp_servers()

    async def get(self, server_id: str) -> McpServerRecord:
        server = await self._storage.get_mcp_server(server_id)
        if server is None:
            raise NotFoundError("mcp_server_not_found", "MCP server not found.")
        return server

    async def create(self, data: McpServerInput) -> McpServerRecord:
        await self._check_name(data.name, None)
        now = utcnow()
        record = McpServerRecord(
            id=uuid.uuid4().hex,
            name=data.name,
            command=data.command,
            args=data.args,
            env=_merge_env({}, data.env),
            enabled=data.enabled,
            record_outcomes=bool(data.record_outcomes),
            created_at=now,
            updated_at=now,
        )
        return await self._storage.save_mcp_server(record)

    async def update(self, server_id: str, data: McpServerInput) -> McpServerRecord:
        current = await self.get(server_id)
        await self._check_name(data.name, server_id)
        changed_launch = (data.command, data.args) != (current.command, current.args)
        updated = current.model_copy(
            update={
                "name": data.name,
                "command": data.command,
                "args": data.args,
                "env": _merge_env(current.env, data.env),
                "enabled": data.enabled,
                "record_outcomes": current.record_outcomes
                if data.record_outcomes is None
                else data.record_outcomes,
                # A different program may offer different tools: discover again.
                "tools": [] if changed_launch else current.tools,
                "updated_at": utcnow(),
            }
        )
        return await self._storage.save_mcp_server(updated)

    async def delete(self, server_id: str) -> None:
        await self.get(server_id)
        await self._storage.delete_mcp_server(server_id)

    async def discover(self, server_id: str) -> McpServerRecord:
        """Start the server, list its tools, stop it. Known tools keep their mode."""
        server = await self.get(server_id)
        # There is no task yet, so a "{workspace}" server is listed in an empty folder.
        with tempfile.TemporaryDirectory(
            prefix="agentforge-mcp-", ignore_cleanup_errors=True
        ) as scratch:
            client = client_for(server, Path(scratch))
            try:
                await client.start()
                found = await client.list_tools()
            except McpError as exc:
                failed = server.model_copy(
                    update={
                        "last_error": scrub(str(exc), secrets_of(server, Path(scratch))),
                        "updated_at": utcnow(),
                    }
                )
                await self._storage.save_mcp_server(failed)
                raise AppError(
                    "mcp_discover_failed", failed.last_error or "Discovery failed."
                ) from exc
            finally:
                await client.close()
        known = {tool.name: tool for tool in server.tools}
        tools = [
            McpToolRecord(
                name=t.name,
                description=t.description,
                input_schema=t.input_schema,
                mode=known[t.name].mode if t.name in known else "off",
                read_only=known[t.name].read_only if t.name in known else False,
            )
            for t in found
        ]
        updated = server.model_copy(
            update={"tools": tools, "last_error": None, "updated_at": utcnow()}
        )
        return await self._storage.save_mcp_server(updated)

    async def set_modes(
        self,
        server_id: str,
        modes: dict[str, McpToolMode],
        read_only: dict[str, bool] | None = None,
    ) -> McpServerRecord:
        server = await self.get(server_id)
        flags = read_only or {}
        known = {tool.name for tool in server.tools}
        unknown = sorted((set(modes) | set(flags)) - known)
        if unknown:
            raise AppError(
                "mcp_unknown_tools", f"Unknown tools: {', '.join(unknown)}. Discover first."
            )
        tools = [
            t.model_copy(
                update={
                    "mode": modes.get(t.name, t.mode),
                    "read_only": flags.get(t.name, t.read_only),
                }
            )
            for t in server.tools
        ]
        updated = server.model_copy(update={"tools": tools, "updated_at": utcnow()})
        return await self._storage.save_mcp_server(updated)

    async def toolkit(self, workspace: Path) -> McpToolkit:
        """Tools for one run in `workspace`, from enabled servers; servers start on first use."""
        servers = [
            s for s in await self.list() if s.enabled and any(t.mode != "off" for t in s.tools)
        ]
        return McpToolkit(servers, workspace)

    async def _check_name(self, name: str, own_id: str | None) -> None:
        # Tool names are mcp_<server>_<tool>, so two servers may not share a name.
        taken = any(s.name.lower() == name.lower() and s.id != own_id for s in await self.list())
        if taken:
            raise AppError("mcp_name_taken", f"An MCP server named '{name}' already exists.")


def _merge_env(current: dict[str, str], incoming: dict[str, str | None]) -> dict[str, str]:
    env: dict[str, str] = {}
    for name, value in incoming.items():
        if not ENV_NAME.match(name):
            raise AppError("mcp_invalid_env", f"'{name}' is not a valid environment variable name.")
        if value is None:
            if name in current:
                env[name] = current[name]
        else:
            env[name] = value
    return env


class McpToolkit:
    """The MCP tools of one run, with the server processes it started."""

    def __init__(self, servers: list[McpServerRecord], workspace: Path) -> None:
        self._servers = {s.id: s for s in servers}
        self._workspace = workspace
        self._clients: dict[str, McpClient] = {}
        self._starting = asyncio.Lock()  # parallel agents share one process per server

    @property
    def servers(self) -> tuple[McpServerRecord, ...]:
        return tuple(self._servers.values())

    @property
    def recording_servers(self) -> tuple[McpServerRecord, ...]:
        return tuple(s for s in self._servers.values() if s.record_outcomes)

    async def call(
        self,
        server: McpServerRecord,
        tool: str,
        args: dict[str, Any],
        *,
        timeout_s: float = CALL_TIMEOUT_S,
    ) -> tuple[bool, str]:
        """Call one tool; returns (ok, text) with secrets scrubbed from failures."""
        secrets = secrets_of(server, self._workspace)
        try:
            client = await self._client(server)
            ok, text = await client.call_tool(tool, args, timeout_s=timeout_s)
        except McpError as exc:
            return False, scrub(str(exc), secrets)
        return ok, text if ok else scrub(text, secrets)

    @property
    def tools(self) -> tuple[Tool, ...]:
        made: list[Tool] = []
        seen: set[str] = set()
        for server in self._servers.values():
            for tool in server.tools:
                if tool.mode == "off":
                    continue
                name = tool_name(server.name, tool.name)
                if name in seen:
                    continue
                seen.add(name)
                made.append(self._tool(server, tool, name))
        return tuple(made)

    async def close(self) -> None:
        for client in self._clients.values():
            await client.close()
        self._clients.clear()

    def _tool(self, server: McpServerRecord, tool: McpToolRecord, name: str) -> Tool:
        async def handler(_workspace: Any, args: dict[str, Any]) -> str:
            if "_invalid_json" in args:
                raise WorkspaceError("Tool arguments were not valid JSON.")
            ok, text = await self.call(server, tool.name, args)
            if not ok:
                raise WorkspaceError(text)
            return text

        schema = (
            tool.input_schema if tool.input_schema.get("type") == "object" else {"type": "object"}
        )
        return Tool(
            name=name,
            description=f"[MCP server '{server.name}'] {tool.description}".strip()[:1000],
            parameters=schema,
            requires_approval=True,
            handler=handler,
            integration="mcp",
            auto_approve=tool.mode == "auto",
            read_only=tool.read_only,
        )

    async def _client(self, server: McpServerRecord) -> McpClient:
        async with self._starting:
            client = self._clients.get(server.id)
            if client is None:
                client = client_for(server, self._workspace)
                try:
                    await client.start()
                except BaseException:
                    await client.close()
                    raise
                self._clients[server.id] = client
            return client
