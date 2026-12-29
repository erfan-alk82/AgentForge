"""GitHub integration against a mocked GitHub API (no network, no real token)."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.agent.github_tools import GITHUB_TOOLS
from agentforge.agent.workspace import Workspace, WorkspaceError
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.github_service import GitHubClient

TOKEN = "ghp_testtoken1234567890abcdef"
API = "https://api.github.test"
TOOLS = {t.name: t for t in GITHUB_TOOLS}


def _github(request: httpx.Request) -> httpx.Response:
    auth_ok = request.headers.get("authorization") == f"Bearer {TOKEN}"
    path = request.url.path
    if not auth_ok:
        return httpx.Response(401, json={"message": "Bad credentials"})
    if path == "/user":
        return httpx.Response(200, json={"login": "octo"})
    if path == "/repos/octo/app":
        return httpx.Response(
            200,
            json={
                "full_name": "octo/app",
                "private": True,
                "default_branch": "main",
                "description": "demo",
                "open_issues_count": 2,
                "html_url": "https://github.com/octo/app",
            },
        )
    if path == "/repos/octo/app/pulls" and request.method == "POST":
        body = json.loads(request.content)
        return httpx.Response(
            201,
            json={"number": 7, "html_url": f"https://github.com/octo/app/pull/7?h={body['head']}"},
        )
    if path == "/repos/octo/app/issues":
        return httpx.Response(
            200,
            json=[
                {"number": 1, "state": "open", "title": "Bug"},
                {"number": 2, "state": "open", "title": "PR", "pull_request": {}},
            ],
        )
    return httpx.Response(404, json={"message": "Not Found"})


def _workspace(tmp_path: Path) -> Workspace:
    client = GitHubClient(httpx.AsyncClient(transport=httpx.MockTransport(_github)), TOKEN, API)
    return Workspace(tmp_path, max_output_chars=5000, command_timeout_s=10, github=client)


@pytest.mark.anyio
async def test_read_tools(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)

    info = await TOOLS["github_repo_info"].handler(ws, {"repo": "octo/app"})
    issues = await TOOLS["github_list_issues"].handler(ws, {"repo": "octo/app"})

    assert "octo/app (private)" in info and "Default branch: main" in info
    assert issues == "#1 [open] Bug", "pull requests are not listed as issues"


@pytest.mark.anyio
async def test_create_pull_request_requires_approval_and_returns_url(tmp_path: Path) -> None:
    tool = TOOLS["github_create_pull_request"]

    result = await tool.handler(
        _workspace(tmp_path),
        {"repo": "octo/app", "title": "Docs", "head": "docs", "base": "main"},
    )

    assert tool.requires_approval
    assert result.startswith("Opened pull request #7: https://github.com/octo/app/pull/7")


@pytest.mark.anyio
@pytest.mark.parametrize("repo", ["octo", "../etc/passwd", "a/b/c", "octo/app; rm -rf /"])
async def test_rejects_malformed_repo_names(tmp_path: Path, repo: str) -> None:
    with pytest.raises(WorkspaceError, match="owner/name"):
        await TOOLS["github_repo_info"].handler(_workspace(tmp_path), {"repo": repo})


@pytest.mark.anyio
async def test_errors_never_leak_the_token(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceError) as info:
        await TOOLS["github_repo_info"].handler(_workspace(tmp_path), {"repo": "octo/missing"})

    assert "404" in str(info.value) and TOKEN not in str(info.value)


def test_git_auth_uses_environment_not_arguments() -> None:
    client = GitHubClient(httpx.AsyncClient(), TOKEN, API)

    env = client.git_env()

    header = base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()
    assert env["GIT_CONFIG_VALUE_0"] == f"AUTHORIZATION: basic {header}"
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert client.scrub(f"fatal: {TOKEN} rejected") == "fatal: *** rejected"


@pytest.mark.anyio
async def test_tools_explain_when_not_connected(tmp_path: Path) -> None:
    ws = Workspace(tmp_path, max_output_chars=5000, command_timeout_s=10)

    with pytest.raises(WorkspaceError, match="not connected"):
        await TOOLS["github_repo_info"].handler(ws, {"repo": "octo/app"})


# -- API: connect, status and tool availability ------------------------------------


@pytest.fixture
def offered() -> list[set[str]]:
    return []


@pytest.fixture
def api(settings: Settings, offered: list[set[str]]) -> Iterator[TestClient]:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.test":
            return _github(request)
        body = json.loads(request.content)
        offered.append({t["function"]["name"] for t in body.get("tools", [])})
        return httpx.Response(200, json={"choices": [{"message": {"content": "done"}}]})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    configured = Settings(**{**settings.__dict__, "github_api": API})
    with TestClient(create_app(configured, http)) as client:
        yield client


def _run_once(api: TestClient, tmp_path: Path) -> dict[str, Any]:
    provider = api.post(
        "/api/v1/providers",
        json={"name": "M", "kind": "openai_compatible", "base_url": "http://m/v1", "model": "m"},
    ).json()["id"]
    run = api.post(
        "/api/v1/runs", json={"task": "t", "provider_id": provider, "workspace": str(tmp_path)}
    ).json()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        current = api.get(f"/api/v1/runs/{run['id']}").json()
        if current["status"] == "completed":
            return current
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def test_connect_status_and_disconnect(api: TestClient) -> None:
    bad = api.put("/api/v1/integrations/github", json={"token": "ghp_wrongtoken000"})
    good = api.put("/api/v1/integrations/github", json={"token": TOKEN})
    status = api.get("/api/v1/integrations/github")

    assert bad.status_code == 400 and "invalid or expired" in bad.json()["error"]["message"]
    shown = {"connected": True, "login": "octo", "token_hint": "…cdef"}
    assert good.json() == {**shown, "url": "https://github.com"}
    assert TOKEN not in status.text
    assert api.delete("/api/v1/integrations/github").status_code == 204
    assert api.get("/api/v1/integrations/github").json()["connected"] is False


def test_github_tools_offered_only_when_connected(
    api: TestClient, offered: list[set[str]], tmp_path: Path
) -> None:
    _run_once(api, tmp_path)
    api.put("/api/v1/integrations/github", json={"token": TOKEN})
    _run_once(api, tmp_path)

    before, after = offered[0], offered[-1]
    assert not any(name.startswith(("github_", "git_")) for name in before)
    assert {"github_create_pull_request", "git_clone", "git_push"} <= after
