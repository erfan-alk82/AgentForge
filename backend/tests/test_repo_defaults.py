"""A repository's default agent, tier, commands and pull request template (#202)."""
# ruff: noqa: F811  (imported fixtures)

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_pull_requests import _approved_spec, _finish, api  # noqa: F401  (fixtures)
from test_repos import REPOS, ConnectableWorld, _connect_github

from agentforge import pr_template
from agentforge.agent.errors import WorkspaceError
from agentforge.agent.tools import GIT_PUSH, TOOLS_BY_NAME
from agentforge.agent.workspace import Workspace
from agentforge.repos import ConnectedRepo, Repositories

TEMPLATE = "## Summary\n\n## Checklist\n- [ ] Tested by @octo, see #5\n"


class TemplateWorld(ConnectableWorld):
    def __init__(self) -> None:
        super().__init__()
        self.asked_for: list[str] = []

    def github(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/octo/app/contents/.github/pull_request_template.md":
            self.asked_for.append(request.url.params["ref"])
            content = base64.b64encode(TEMPLATE.encode()).decode()
            return httpx.Response(200, json={"content": content})
        return super().github(request)


@pytest.fixture
def world() -> TemplateWorld:
    return TemplateWorld()


def test_the_template_keeps_its_headings_and_cannot_mention_anyone() -> None:
    quiet = pr_template._quiet(TEMPLATE)
    filled = pr_template.fill(quiet, "It adds delete.")

    assert filled.startswith("## Summary\n\nIt adds delete.\n")
    assert "@octo" not in filled and "#5" not in filled and "## Checklist" in filled
    assert pr_template.fill("- [ ] Tested", "Text") == "Text\n\n- [ ] Tested"


@pytest.mark.parametrize("follow", [True, None])
def test_a_pull_request_follows_the_template_only_when_asked(
    api: TestClient, world: TemplateWorld, follow: bool | None
) -> None:
    _approved_spec(api)
    assert api.post(f"{REPOS}/repos", json={"repo": "octo/app"}).status_code == 201
    assert api.put(f"{REPOS}/defaults", json={"pr_template": follow}).status_code == 200
    task = _finish(api, world, "Write the acceptance tests")
    url = f"/api/v1/tasks/{task}/pull-request"

    preview = api.post(f"{url}/preview", json={}).json()

    assert ("## Checklist" in preview["body"]) is bool(follow), preview["body"]
    assert world.asked_for == (["main"] if follow else [])


def _events_of(api: TestClient, run_id: str) -> list[dict[str, Any]]:
    deadline = time.monotonic() + 30
    while True:
        events = api.get(f"/api/v1/runs/{run_id}/events.json").json()
        if any(e["type"] in ("run.completed", "run.failed") for e in events):
            return events
        assert time.monotonic() < deadline, events
        time.sleep(0.02)


def test_a_task_in_the_linked_folder_gets_the_repositorys_agent(
    api: TestClient, world: TemplateWorld
) -> None:
    _connect_github(api)
    folder = api.get("/api/v1/workspaces").json()[0]["path"]
    made = api.post(f"{REPOS}/repos", json={"repo": "octo/app", "workspace": folder})
    assert made.status_code == 201, made.text
    body = {"name": "a", "kind": "openai_compatible", "base_url": "http://m.test/v1", "model": "a"}
    provider = api.post("/api/v1/providers", json=body).json()["id"]
    agent = {"name": "Repo hand", "role": "executor", "instructions": "Work."}
    agent_id = api.post("/api/v1/agents", json=agent).json()["id"]
    settings = {"agent_id": agent_id, "model_tier": "mid"}
    own = {"workspace": folder, "settings": settings}
    assert api.put(f"{REPOS}/repos/octo/app", json=own).status_code == 200
    world.replies = ["Done."]

    run = api.post("/api/v1/runs", json={"task": "Look", "provider_id": provider}).json()

    events = _events_of(api, run["id"])
    assert "Repo hand" in str(events), events


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "cd x && git -C . push origin main",
        'git -c a="b c" push --force',
        "git.exe push",
    ],
)
def test_a_push_in_a_command_is_recognised(command: str) -> None:
    assert GIT_PUSH.search(command)


@pytest.mark.parametrize("command", ["git stash push", "git log --grep push", "git status"])
def test_other_git_commands_are_not_a_push(command: str) -> None:
    assert not GIT_PUSH.search(command)


@pytest.mark.anyio
async def test_a_command_cannot_push_round_the_repositorys_rules(tmp_path: Path) -> None:
    connected = Repositories(repos=[ConnectedRepo(repo="octo/app")])
    workspace = Workspace(tmp_path, max_output_chars=800, command_timeout_s=30, repos=connected)

    with pytest.raises(WorkspaceError, match="git_push"):
        await TOOLS_BY_NAME["run_command"].handler(workspace, {"command": "git push origin main"})
