"""MCP integration: client protocol, explicit tool modes, secret handling, API."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.permissions import allowed, needs_approval
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.errors import AppError
from agentforge.mcp_client import McpClient, McpError
from agentforge.mcp_service import McpServerInput, McpService, scrub, tool_name
from agentforge.models import Permissions
from agentforge.storage import Storage

SERVER = str(Path(__file__).with_name("fake_mcp_server.py"))
SECRET = "sk-test-secret-value"
POLL_TIMEOUT_S = 15.0
ECHO_RESULT = "echo: from run\n[image omitted]"


@pytest.fixture
def service(tmp_path: Path) -> Iterator[McpService]:
    storage = Storage(tmp_path / "mcp.db")
    yield McpService(storage)
    storage.close()


def _input(**overrides: Any) -> McpServerInput:
    data: dict[str, Any] = {
        "name": "fake",
        "command": sys.executable,
        "args": [SERVER],
        "env": {"FAKE_TOKEN": SECRET},
    }
    return McpServerInput(**{**data, **overrides})


async def _discovered(service: McpService, modes: dict[str, Any] | None = None) -> str:
    server = await service.discover((await service.create(_input())).id)
    if modes:
        await service.set_modes(server.id, modes)
    return server.id


@pytest.mark.anyio
async def test_client_lists_all_pages_and_calls_tools() -> None:
    client = McpClient(sys.executable, [SERVER], {})
    try:
        await client.start()
        tools = await client.list_tools()
        assert [t.name for t in tools] == ["echo", "leak"]
        assert tools[0].input_schema["properties"]["text"]["type"] == "string"
        assert await client.call_tool("echo", {"text": "hi"}) == (True, "echo: hi\n[image omitted]")
        ok, _ = await client.call_tool("leak", {})
        assert not ok
        with pytest.raises(McpError, match="no such method"):
            await client.request("resources/list", {})
    finally:
        await client.close()


@pytest.mark.anyio
async def test_client_reports_a_missing_program() -> None:
    with pytest.raises(McpError, match="Could not start"):
        await McpClient("definitely-not-a-real-mcp-server", [], {}).start()


@pytest.mark.anyio
async def test_discovered_tools_start_off_and_keep_their_modes(service: McpService) -> None:
    server_id = await _discovered(service)
    server = await service.get(server_id)
    assert {t.name: t.mode for t in server.tools} == {"echo": "off", "leak": "off"}
    assert (await service.toolkit(Path.cwd())).tools == ()

    await service.set_modes(server_id, {"echo": "auto", "leak": "ask"})
    again = await service.discover(server_id)
    assert {t.name: t.mode for t in again.tools} == {"echo": "auto", "leak": "ask"}
    with pytest.raises(AppError, match="Unknown tools"):
        await service.set_modes(server_id, {"nope": "auto"})


@pytest.mark.anyio
async def test_toolkit_runs_tools_and_scrubs_secrets(service: McpService) -> None:
    await _discovered(service, {"echo": "auto", "leak": "ask"})
    toolkit = await service.toolkit(Path.cwd())
    try:
        tools = {t.name: t for t in toolkit.tools}
        echo, leak = tools["mcp_fake_echo"], tools["mcp_fake_leak"]
        assert echo.auto_approve and not leak.auto_approve
        assert await echo.handler(None, {"text": "hello"}) == "echo: hello\n[image omitted]"
        with pytest.raises(WorkspaceError) as caught:
            await leak.handler(None, {})
        assert SECRET not in str(caught.value) and "***" in str(caught.value)
    finally:
        await toolkit.close()


@pytest.mark.anyio
async def test_mcp_tools_follow_their_own_mode(service: McpService) -> None:
    await _discovered(service, {"echo": "auto", "leak": "ask"})
    toolkit = await service.toolkit(Path.cwd())
    tools = {t.name: t for t in toolkit.tools}
    everything_off = Permissions(files="off", commands="off", github="off")
    assert len(allowed(toolkit.tools, everything_off)) == 2
    assert not needs_approval(tools["mcp_fake_echo"], {}, None)
    assert needs_approval(tools["mcp_fake_leak"], {}, Permissions(files="auto"))


@pytest.mark.anyio
async def test_disabled_servers_offer_no_tools(service: McpService) -> None:
    server_id = await _discovered(service, {"echo": "auto"})
    await service.update(server_id, _input(enabled=False, env={"FAKE_TOKEN": None}))
    assert (await service.toolkit(Path.cwd())).tools == ()


@pytest.mark.anyio
async def test_update_keeps_secrets_and_resets_tools_on_a_new_command(
    service: McpService,
) -> None:
    server_id = await _discovered(service)
    kept = await service.update(server_id, _input(env={"FAKE_TOKEN": None}))
    assert kept.env == {"FAKE_TOKEN": SECRET} and len(kept.tools) == 2
    moved = await service.update(server_id, _input(args=[SERVER, "--other"]))
    assert moved.tools == []
    with pytest.raises(AppError, match="not a valid environment variable"):
        await service.create(_input(name="other", env={"BAD NAME": "x"}))
    with pytest.raises(AppError, match="already exists"):
        await service.create(_input(name="FAKE"))


@pytest.mark.anyio
async def test_failed_discovery_is_saved_on_the_server(service: McpService) -> None:
    server = await service.create(_input(command="definitely-not-a-real-mcp-server"))
    with pytest.raises(AppError):
        await service.discover(server.id)
    assert (await service.get(server.id)).last_error


def test_names_and_scrub() -> None:
    assert tool_name("my server", "do.thing") == "mcp_my_server_do_thing"
    assert len(tool_name("s" * 80, "t")) == 64
    assert scrub(f"bad {SECRET}", [SECRET, ""]) == "bad ***"


def test_api_never_returns_env_values(client: TestClient) -> None:
    body = {"name": "fake", "command": sys.executable, "args": [SERVER]}
    created = client.post("/api/v1/mcp/servers", json={**body, "env": {"FAKE_TOKEN": SECRET}})
    assert created.status_code == 201, created.text
    server = created.json()
    assert server["env_names"] == ["FAKE_TOKEN"] and SECRET not in created.text

    found = client.post(f"/api/v1/mcp/servers/{server['id']}/discover")
    assert [t["mode"] for t in found.json()["tools"]] == ["off", "off"]
    url = f"/api/v1/mcp/servers/{server['id']}/tools"
    assert client.put(url, json={"modes": {"echo": "ask"}}).json()["tools"][0]["mode"] == "ask"
    assert client.put(url, json={"modes": {"echo": "always"}}).status_code == 422
    assert client.put(url, json={"modes": {"nope": "ask"}}).status_code == 400

    listed = client.get("/api/v1/mcp/servers")
    assert SECRET not in listed.text and len(listed.json()) == 1
    bad_name = client.post("/api/v1/mcp/servers", json={**body, "name": "bad name"})
    assert bad_name.status_code == 422
    assert client.delete(f"/api/v1/mcp/servers/{server['id']}").status_code == 204
    assert client.get("/api/v1/mcp/servers").json() == []


def _model_calling(tool: str) -> Callable[[httpx.Request], httpx.Response]:
    """Calls `tool` once if offered, then finishes with the tool's output."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        offered = {t["function"]["name"] for t in body.get("tools") or []}
        results = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        if results or tool not in offered:
            text = results[0] if results else "not offered"
            return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})
        call = {
            "id": "c1",
            "type": "function",
            "function": {"name": tool, "arguments": json.dumps({"text": "from run"})},
        }
        message = {"content": "", "tool_calls": [call]}
        return httpx.Response(200, json={"choices": [{"message": message}]})

    return handler


def _start_mcp_run(api: TestClient, tmp_path: Path, mode: str) -> str:
    provider = {"name": "Mock", "kind": "openai_compatible", "base_url": "http://mock/v1"}
    provider_id = api.post("/api/v1/providers", json={**provider, "model": "m"}).json()["id"]
    body = {"name": "fake", "command": sys.executable, "args": [SERVER]}
    server = api.post("/api/v1/mcp/servers", json=body).json()
    api.post(f"/api/v1/mcp/servers/{server['id']}/discover")
    api.put(f"/api/v1/mcp/servers/{server['id']}/tools", json={"modes": {"echo": mode}})
    workspace = tmp_path / "ws"
    workspace.mkdir()
    task = {"task": "echo", "provider_id": provider_id, "workspace": str(workspace)}
    return str(api.post("/api/v1/runs", json=task).json()["id"])


def _wait_while_running(api: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + POLL_TIMEOUT_S
    while (current := api.get(f"/api/v1/runs/{run_id}").json())["status"] == "running":
        assert time.monotonic() < deadline, "run did not settle"
        time.sleep(0.02)
    return dict(current)


def test_executor_runs_an_auto_mcp_tool_without_asking(settings: Settings, tmp_path: Path) -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(_model_calling("mcp_fake_echo")))
    with TestClient(create_app(settings, http)) as api:
        run = _wait_while_running(api, _start_mcp_run(api, tmp_path, "auto"))
        assert run["status"] == "completed", run
        assert run["result"] == ECHO_RESULT
        assert api.get("/api/v1/approvals", params={"status": "pending"}).json() == []


def test_ask_mcp_tool_waits_for_approval(settings: Settings, tmp_path: Path) -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(_model_calling("mcp_fake_echo")))
    with TestClient(create_app(settings, http)) as api:
        run_id = _start_mcp_run(api, tmp_path, "ask")
        assert _wait_while_running(api, run_id)["status"] == "awaiting_approval"
        [pending] = api.get("/api/v1/approvals", params={"status": "pending"}).json()
        assert pending["tool"] == "mcp_fake_echo"
        api.post(f"/api/v1/approvals/{pending['id']}", json={"decision": "approve"})
        time.sleep(0.05)
        run = _wait_while_running(api, run_id)
        assert run["status"] == "completed", run
        assert run["result"] == ECHO_RESULT
