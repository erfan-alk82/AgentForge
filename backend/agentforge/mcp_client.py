"""A minimal Model Context Protocol (MCP) client for stdio servers.

Only what AgentForge needs: start a server process, `initialize`, list tools
(`tools/list`, paginated) and call them (`tools/call`). Messages are JSON-RPC
2.0, one JSON object per line on stdin/stdout. A reader thread feeds replies to
a queue, so this works with any asyncio event loop (including Windows).

The server is a program the user configured; it runs with the user's rights.
Its output is untrusted data and is passed to the model as tool output only.
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import shutil
import subprocess
import threading
from collections import deque
from dataclasses import dataclass
from typing import Any

PROTOCOL_VERSION = "2025-06-18"
START_TIMEOUT_S = 30.0
CALL_TIMEOUT_S = 120.0
MAX_STDERR_LINES = 20
MAX_TOOL_PAGES = 20


class McpError(Exception):
    """An MCP failure that is safe to show to the user and the model."""


@dataclass(frozen=True)
class McpTool:
    name: str
    description: str
    input_schema: dict[str, Any]


class McpClient:
    def __init__(
        self, command: str, args: list[str], env: dict[str, str], cwd: str | None = None
    ) -> None:
        self._command = command
        self._args = args
        self._env = env
        self._cwd = cwd
        self._process: subprocess.Popen[str] | None = None
        self._replies: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=MAX_STDERR_LINES)
        self._next_id = 0
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        executable = shutil.which(self._command) or self._command
        try:
            # Popen returns once the process is spawned; reads happen in threads.
            self._process = subprocess.Popen(  # noqa: ASYNC220
                [executable, *self._args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env={**os.environ, **self._env},
                cwd=self._cwd,
                bufsize=1,
            )
        except OSError as exc:
            raise McpError(f"Could not start '{self._command}': {exc.strerror or exc}") from exc
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        await self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "AgentForge", "version": "0.1"},
            },
            timeout_s=START_TIMEOUT_S,
        )
        await self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def list_tools(self) -> list[McpTool]:
        tools: list[McpTool] = []
        cursor: str | None = None
        for _ in range(MAX_TOOL_PAGES):
            result = await self.request("tools/list", {"cursor": cursor} if cursor else {})
            for raw in result.get("tools") or []:
                if isinstance(raw, dict) and isinstance(raw.get("name"), str):
                    schema = raw.get("inputSchema")
                    tools.append(
                        McpTool(
                            raw["name"],
                            str(raw.get("description") or ""),
                            schema if isinstance(schema, dict) else {"type": "object"},
                        )
                    )
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    async def call_tool(
        self, name: str, arguments: dict[str, Any], *, timeout_s: float = CALL_TIMEOUT_S
    ) -> tuple[bool, str]:
        """Returns (ok, text). Non-text content is summarised, not passed through."""
        result = await self.request(
            "tools/call", {"name": name, "arguments": arguments}, timeout_s=timeout_s
        )
        parts = []
        for item in result.get("content") or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            else:
                parts.append(f"[{item.get('type', 'content')} omitted]")
        return not result.get("isError", False), "\n".join(parts) or "(no output)"

    async def request(
        self, method: str, params: dict[str, Any], *, timeout_s: float = CALL_TIMEOUT_S
    ) -> dict[str, Any]:
        async with self._lock:  # one request at a time keeps replies in order
            self._next_id += 1
            request_id = self._next_id
            await self._send(
                {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
            )
            while True:
                try:
                    message = await asyncio.to_thread(self._replies.get, True, timeout_s)
                except queue.Empty as exc:
                    raise McpError(f"The MCP server did not answer '{method}' in time.") from exc
                if message is None:
                    raise McpError(f"The MCP server stopped. {self._stderr_tail()}".strip())
                if message.get("id") != request_id:
                    continue  # notifications or stale replies
                if "error" in message:
                    error = message["error"] if isinstance(message["error"], dict) else {}
                    raise McpError(f"MCP error: {error.get('message', 'unknown error')}")
                result = message.get("result")
                return result if isinstance(result, dict) else {}

    async def close(self) -> None:
        process = self._process
        if process is None or process.poll() is not None:
            return
        try:
            if process.stdin:
                process.stdin.close()
            await asyncio.to_thread(process.wait, 3)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()

    async def _send(self, message: dict[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None or process.poll() is not None:
            raise McpError(f"The MCP server is not running. {self._stderr_tail()}".strip())
        line = json.dumps(message) + "\n"
        try:
            await asyncio.to_thread(self._write, process, line)
        except OSError as exc:
            raise McpError(f"Could not write to the MCP server: {exc}") from exc

    @staticmethod
    def _write(process: subprocess.Popen[str], line: str) -> None:
        assert process.stdin is not None
        process.stdin.write(line)
        process.stdin.flush()

    def _read_stdout(self) -> None:
        assert self._process and self._process.stdout
        for line in self._process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue  # servers may log to stdout; ignore non-JSON lines
            if isinstance(message, dict):
                self._replies.put(message)
        self._replies.put(None)

    def _read_stderr(self) -> None:
        assert self._process and self._process.stderr
        for line in self._process.stderr:
            self._stderr.append(line.rstrip())

    def _stderr_tail(self) -> str:
        return " | ".join(list(self._stderr)[-3:])[:300]
