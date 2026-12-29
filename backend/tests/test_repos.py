"""Repositories connected to a project, against a fake GitHub (#202)."""
# ruff: noqa: F811  (the imported `api` fixture)

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_pull_requests import (  # noqa: F401  (fixtures)
    TOKEN,
    World,
    _approved_spec,
    _finish,
    _git,
    api,
)

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.github_tools import GITHUB_TOOLS
from agentforge.agent.workspace import Workspace
from agentforge.github_service import GitHubClient
from agentforge.repos import ConnectedRepo, RepoSettings, Repositories, remote_repo

REPOS = "/api/v1/settings/github"


class ConnectableWorld(World):
    def __init__(self) -> None:
        super().__init__()
        self.added: list[tuple[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        # A reply written out in full is a model message that calls tools.
        reply = self.replies[0] if self.replies else None
        if request.method == "POST" and request.url.host == "m.test" and isinstance(reply, dict):
            if "choices" in reply:
                return httpx.Response(200, json=self.replies.pop(0))
        return super().__call__(request)

    def github(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/octo/app":
            info = {"full_name": "octo/app", "private": True, "default_branch": "main"}
            info["permissions"] = {"pull": True, "push": False}
            return httpx.Response(200, json=info, headers={"x-ratelimit-remaining": "42"})
        if path == "/user/repos":
            found = [{"full_name": "octo/app", "private": True}]
            return httpx.Response(200, json=found)
        if path.endswith(("/issues", "/check-runs")) and request.method == "GET":
            if "check-runs" in path:
                return httpx.Response(403, json={"message": "Forbidden"})
            return httpx.Response(200, json=[])
        if path.endswith(("/labels", "/assignees", "/requested_reviewers")):
            self.added.append((path, json.loads(request.content)))
            return httpx.Response(201, json={})
        return super().github(request)


@pytest.fixture
def world() -> ConnectableWorld:
    return ConnectableWorld()


def _connect_github(client: TestClient) -> None:
    assert client.put("/api/v1/integrations/github", json={"token": TOKEN}).status_code == 200


def test_connecting_shows_rights_and_health_in_words(api: TestClient) -> None:
    _connect_github(api)
    assert api.get(f"{REPOS}/available", params={"q": "app"}).json()[0]["repo"] == "octo/app"

    made = api.post(f"{REPOS}/repos", json={"repo": "octo/app"})

    assert made.status_code == 201, made.text
    [repo] = made.json()["repos"]
    assert repo["rights"] == {
        "private": True,
        "read_code": True,
        "push": False,
        "read_issues": True,
        "read_pulls": True,
        "read_checks": False,
    }
    assert repo["health"]["rate_remaining"] == 42 and TOKEN not in made.text
    assert api.post(f"{REPOS}/repos", json={"repo": "OCTO/APP"}).status_code == 409
    assert api.delete(f"{REPOS}/repos/octo/app").json()["repos"] == []


def test_a_second_project_never_sees_anothers_repositories(api: TestClient) -> None:
    _connect_github(api)
    assert api.post(f"{REPOS}/repos", json={"repo": "octo/app"}).status_code == 201
    other = api.post("/api/v1/projects", json={"name": "Second"}).json()["id"]

    seen = api.get(f"{REPOS}/repos", headers={"X-AgentForge-Project": other})

    assert seen.status_code == 200, seen.text
    assert seen.json()["repos"] == []
    assert len(api.get(f"{REPOS}/repos").json()["repos"]) == 1


def test_the_settings_reach_branches_and_pull_requests(
    api: TestClient, world: ConnectableWorld
) -> None:
    _approved_spec(api)
    assert api.post(f"{REPOS}/repos", json={"repo": "octo/app"}).status_code == 201
    defaults = {"labels": ["agent"], "pr_draft": True, "branch_pattern": "bot/{slug}-{id}"}
    assert api.put(f"{REPOS}/defaults", json=defaults).status_code == 200
    own = {"reviewers": ["mona"], "base_branch": "develop"}
    assert api.put(f"{REPOS}/repos/octo/app", json={"settings": own}).status_code == 200
    task = _finish(api, world, "Write the acceptance tests")
    url = f"/api/v1/tasks/{task}/pull-request"

    preview = api.post(f"{url}/preview", json={}).json()
    assert preview["head"].startswith("bot/write-the-acceptance-tests-"), preview
    assert preview["base"] == "develop"
    approved = {key: preview[key] for key in ("repo", "head", "base", "digest")}
    assert api.post(url, json=approved).status_code == 200

    assert world.opened[0]["draft"] is True and world.opened[0]["base"] == "develop"
    assert [body for _, body in world.added] == [{"labels": ["agent"]}, {"reviewers": ["mona"]}]


@pytest.mark.parametrize(
    "bad",
    [{"base_branch": "-x"}, {"branch_pattern": "same"}, {"commit_style": "fixed"}],
)
def test_a_setting_that_would_break_git_is_refused(api: TestClient, bad: dict) -> None:
    assert api.put(f"{REPOS}/defaults", json=bad).status_code == 422


def test_a_repositorys_choices_win_over_the_projects() -> None:
    defaults = RepoSettings(
        commit_style="feat: {title}", labels=["a"], actions={"push": "off", "comment": "off"}
    )
    link = ConnectedRepo(repo="o/a", workspace="/w", settings=RepoSettings(actions={"push": "ask"}))
    found = Repositories(defaults=defaults, repos=[link]).effective("O/A")
    assert found is not None
    assert found.mode("push") == "ask" and found.mode("comment") == "off"
    assert found.mode("open_prs") == "ask" and found.mode("read") == "allowed"
    assert found.commit_message("Add x") == "feat: Add x" and found.labels == ["a"]
    assert Repositories(defaults=defaults).effective("o/a") is None
    assert remote_repo("git@github.com:o/a.git", "github.com") == "o/a"
    assert remote_repo("https://evil.example.com/github.com.x/o/a", "github.com") is None


def _workspace(root: Path, repos: Repositories) -> Workspace:
    client = GitHubClient(httpx.AsyncClient(), TOKEN)
    return Workspace(root, max_output_chars=8000, command_timeout_s=30, github=client, repos=repos)


@pytest.fixture
def clone(tmp_path: Path) -> Iterator[Path]:
    root = tmp_path / "clone"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "a.txt").write_text("a", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "first")
    _git(root, "remote", "add", "origin", "https://github.com/octo/app.git")
    yield root


@pytest.mark.anyio
@pytest.mark.parametrize("branch", ["main", "heads/main", "refs/heads/Main", "HEAD"])
async def test_pushing_to_the_base_branch_is_never_allowed(clone: Path, branch: str) -> None:
    link = ConnectedRepo(
        repo="octo/app",
        default_branch="main",
        settings=RepoSettings(actions={"push": "allowed"}),
    )
    [push] = [t for t in GITHUB_TOOLS if t.name == "git_push"]
    workspace = _workspace(clone, Repositories(repos=[link]))
    assert push.gate is not None
    assert await push.gate(workspace, {"branch": branch}) == "allowed"

    with pytest.raises(WorkspaceError, match="base branch"):
        await push.handler(workspace, {"branch": branch})

    heads = subprocess.run(  # noqa: ASYNC221  (a test reading its own repository)
        ["git", "-C", str(clone), "for-each-ref", "refs/remotes"], capture_output=True, text=True
    )
    assert heads.stdout == ""


@pytest.mark.anyio
async def test_an_action_has_the_rule_of_the_repository_it_names(clone: Path) -> None:
    link = ConnectedRepo(repo="octo/app", settings=RepoSettings(actions={"comment": "off"}))
    [comment] = [t for t in GITHUB_TOOLS if t.name == "github_comment"]
    workspace = _workspace(clone, Repositories(repos=[link]))
    assert comment.gate is not None
    assert await comment.gate(workspace, {"repo": "Octo/App"}) == "off"
    assert await comment.gate(workspace, {"repo": "octo/other"}) is None


def test_a_new_tasks_agent_is_held_to_the_rule(api: TestClient, world: ConnectableWorld) -> None:
    _connect_github(api)
    assert api.post(f"{REPOS}/repos", json={"repo": "octo/app"}).status_code == 201
    own = {"actions": {"comment": "off"}}
    assert api.put(f"{REPOS}/repos/octo/app", json={"settings": own}).status_code == 200
    arguments = json.dumps({"repo": "octo/app", "number": 1, "body": "hi"})
    call = {"id": "c1", "type": "function"}
    call["function"] = {"name": "github_comment", "arguments": arguments}
    world.replies = [{"choices": [{"message": {"content": None, "tool_calls": [call]}}]}]
    body = {"name": "a", "kind": "openai_compatible", "base_url": "http://m.test/v1", "model": "a"}
    provider = api.post("/api/v1/providers", json=body).json()["id"]

    run = api.post("/api/v1/runs", json={"task": "Comment", "provider_id": provider}).json()

    deadline = time.monotonic() + 30
    while True:
        events = api.get(f"/api/v1/runs/{run['id']}/events.json").json()
        results = [e["data"] for e in events if e["type"] == "tool.result"]
        if results:
            break
        assert time.monotonic() < deadline, events
        time.sleep(0.02)
    assert results[0]["rejected"] is True and "turns that off" in results[0]["output"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("actions", "expected"),
    [({}, None), ({"read": "allowed"}, None), ({"read": "ask"}, "ask"), ({"read": "off"}, "off")],
)
async def test_a_repository_rule_never_lets_a_clone_skip_the_tasks_permissions(
    clone: Path, actions: dict, expected: str | None
) -> None:
    link = ConnectedRepo(repo="octo/app", settings=RepoSettings(actions=actions))
    [tool] = [t for t in GITHUB_TOOLS if t.name == "git_clone"]
    assert tool.gate is not None and tool.requires_approval

    rule = await tool.gate(_workspace(clone, Repositories(repos=[link])), {"repo": "octo/app"})

    assert rule == expected
