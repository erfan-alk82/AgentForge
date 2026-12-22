"""`agentforge runner`: lend this computer's folder to tasks you start on a server."""

from __future__ import annotations

import asyncio
import getpass
import logging
import os
import platform
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from agentforge.agent.tools import CORE_TOOLS
from agentforge.agent.workspace import Workspace, WorkspaceError, shell_name
from agentforge.config import Settings
from agentforge.runners import MAX_OUTPUT_CHARS

logger = logging.getLogger(__name__)

TOOLS = {tool.name: tool for tool in CORE_TOOLS}
LOOPBACK = ("127.0.0.1", "localhost", "::1")
RETRY_S = 5.0


def check_server(url: str, *, insecure: bool) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("--server is an http:// or https:// address.")
    if parts.scheme == "http" and parts.hostname not in LOOPBACK and not insecure:
        raise ValueError(
            "That address is not encrypted: the password and your files would cross the "
            "network in plain text. Use https://, or --insecure on a network you trust."
        )
    return url.rstrip("/")


async def execute(
    workspace: Workspace, job: dict[str, Any], *, allow_commands: bool
) -> tuple[bool, str | None]:
    """Carry out one tool call inside the runner's folder."""
    tool = TOOLS.get(job["tool"])
    if tool is None:
        return False, f"This runner has no tool called {job['tool']}."
    if tool.name == "run_command" and not allow_commands:
        return False, "This runner doesn't run commands."
    try:
        if job["kind"] == "preview":
            preview = tool.preview
            output = await preview(workspace, job["arguments"]) if preview else None
        else:
            output = await tool.handler(workspace, job["arguments"])
    except WorkspaceError as exc:
        return False, str(exc)
    except OSError as exc:
        return False, exc.strerror or str(exc)
    return True, output[:MAX_OUTPUT_CHARS] if output is not None else None


def _checked_folder(folder: Path) -> Path:
    folder = folder.expanduser().resolve()
    if not folder.is_dir():
        raise ValueError(f"There is no folder at {folder}.")
    return folder


async def run_runner(
    server: str,
    folder: Path,
    name: str,
    project: str,
    *,
    allow_commands: bool,
    settings: Settings,
) -> int:
    folder = await asyncio.to_thread(_checked_folder, folder)
    workspace = Workspace(
        folder,
        max_output_chars=settings.max_tool_output_chars,
        command_timeout_s=settings.command_timeout_s,
    )
    async with httpx.AsyncClient(base_url=server, timeout=60) as client:
        token = await _register(client, name, project)
        print(f"Connected. Tasks you start on '{name}' now work in {folder}. Ctrl+C to stop.")
        headers = {"Authorization": f"Bearer {token}"}
        try:
            await serve(client, headers, workspace, allow_commands=allow_commands)
        finally:
            try:
                await client.delete("/api/v1/runner-agent", headers=headers)
            except httpx.HTTPError:
                logger.debug("Could not tell the server the runner stopped")
    return 0


async def serve(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    workspace: Workspace,
    *,
    allow_commands: bool,
) -> None:
    while True:
        try:
            reply = await client.get("/api/v1/runner-agent/jobs", headers=headers)
            if reply.status_code == 401:
                raise RuntimeError("The server no longer knows this runner. Start it again.")
            reply.raise_for_status()
            job = reply.json()["job"]
            if job is None:
                continue
            verb = "Running" if job["kind"] == "call" else "Previewing"
            print(f"{verb} {job['tool']}")
            ok, output = await execute(workspace, job, allow_commands=allow_commands)
            await client.post(
                f"/api/v1/runner-agent/jobs/{job['id']}",
                headers=headers,
                json={"ok": ok, "output": output},
            )
        except httpx.HTTPError as exc:
            logger.warning("Can't reach the server (%s); trying again.", type(exc).__name__)
            await asyncio.sleep(RETRY_S)


async def _register(client: httpx.AsyncClient, name: str, project: str) -> str:
    """Sign in (or use the local token), register, and sign out again."""
    token = os.environ.get("AGENTFORGE_AUTH_TOKEN", "").strip()
    signed_in = not token
    if signed_in:
        user = await asyncio.to_thread(input, "User name: ")
        password = await asyncio.to_thread(getpass.getpass, "Password: ")
        reply = await client.post("/api/v1/auth/login", json={"name": user, "password": password})
        if reply.status_code != 200:
            raise RuntimeError(_message(reply))
        token = reply.json()["token"]
        client.cookies.clear()
    headers = {"Authorization": f"Bearer {token}"}
    if project:
        headers["X-AgentForge-Project"] = await _project_id(client, headers, project)
    system = f"{platform.system()}, {shell_name()}"
    try:
        reply = await client.post(
            "/api/v1/runners", headers=headers, json={"name": name, "system": system}
        )
        if reply.status_code != 201:
            raise RuntimeError(_message(reply))
        return reply.json()["token"]
    finally:
        if signed_in:
            await client.post("/api/v1/auth/logout", headers=headers)


async def _project_id(client: httpx.AsyncClient, headers: dict[str, str], wanted: str) -> str:
    reply = await client.get("/api/v1/projects", headers=headers)
    reply.raise_for_status()
    for project in reply.json():
        if wanted in (project["id"], project["name"]):
            return project["id"]
    raise ValueError(f"You are not in a project called {wanted}.")


def _message(reply: httpx.Response) -> str:
    try:
        return reply.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return f"The server answered {reply.status_code}."
