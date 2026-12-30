"""Tracked tasks from issues, planning one, the board and what belongs to an issue (#204)."""
# ruff: noqa: F811  (imported fixtures)

from __future__ import annotations

import json
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_issues import IssueWorld, _events_until, _raw, _setup
from test_pull_requests import SPEC_DRAFT, api  # noqa: F401  (fixtures)

from agentforge import issue_work
from agentforge.issues import IssueDetail

ISSUES = "/api/v1/repos/octo/app/issues"


class BoardWorld(IssueWorld):
    def __init__(self) -> None:
        super().__init__()
        self.tool_prompts = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "m.test" and request.method == "POST":
            system = json.loads(request.content)["messages"][0]["content"]
            if "PRODUCT OWNER" in system:
                reply = SPEC_DRAFT if "Write the specification" in system else {"questions": []}
                message = {"content": json.dumps(reply)}
                return httpx.Response(200, json={"choices": [{"message": message}]})
            if self.calls and '"git_push"' not in request.content.decode():
                done = {"content": "Done."}  # a planner has no tool that pushes
                return httpx.Response(200, json={"choices": [{"message": done}]})
        return super().__call__(request)

    def github(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/octo/app/issues/5":
            return httpx.Response(200, json=_raw(5, title="Add the store", body="Small."))
        if path == "/repos/octo/app/issues/5/comments":
            return httpx.Response(200, json=[])
        if path == "/repos/octo/app/issues/3/dependencies/blocked_by":
            found = {"number": 5, "repository_url": "https://api.github.test/repos/octo/app"}
            return httpx.Response(200, json=[found])
        if path.endswith(("/timeline", "/dependencies/blocked_by")):
            return httpx.Response(200, json=[])
        return super().github(request)


@pytest.fixture
def world() -> BoardWorld:
    return BoardWorld()


def _linked(api: TestClient) -> str:
    provider = _setup(api)
    folder = api.get("/api/v1/workspaces").json()[0]["path"]
    body = {"workspace": folder, "settings": {}}
    saved = api.put("/api/v1/settings/github/repos/octo/app", json=body)
    assert saved.status_code == 200, saved.text
    return provider


def _until_done(api: TestClient, task_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 60
    while True:
        [task] = [t for t in api.get("/api/v1/tasks").json() if t["id"] == task_id]
        if task["status"] == "done":
            return task
        assert time.monotonic() < deadline, task
        time.sleep(0.05)


def test_several_issues_become_tasks_blockers_first_and_only_once(api: TestClient) -> None:
    provider = _linked(api)
    body = {"numbers": [3, 5], "provider_id": provider}

    first = api.post(f"{ISSUES}/board", json=body)
    again = api.post(f"{ISSUES}/board", json=body)

    assert first.status_code == 201, first.text
    assert [t["title"] for t in first.json()] == ["Add the store", "Delete button is missing"]
    assert [t["id"] for t in again.json()] == [t["id"] for t in first.json()]
    tasks = {t["title"]: t for t in api.get("/api/v1/tasks").json()}
    blocked = tasks["Delete button is missing"]
    assert blocked["depends_on"] == [tasks["Add the store"]["id"]] and not blocked["ready"]
    assert blocked["spec_id"] == "" and blocked["run_id"] is None  # nothing was started
    assert api.get("/api/v1/runs").json() == []


def test_a_repository_needs_a_folder_first(api: TestClient) -> None:
    provider = _setup(api)

    refused = api.post(f"{ISSUES}/board", json={"numbers": [3], "provider_id": provider})

    assert refused.status_code == 409 and "Link a folder" in refused.text


def test_a_quick_task_runs_on_its_own_branch_and_finishes_with_the_issue(
    api: TestClient, world: BoardWorld
) -> None:
    provider = _linked(api)
    [added] = api.post(f"{ISSUES}/board", json={"numbers": [5], "provider_id": provider}).json()

    started = api.post(f"/api/v1/tasks/{added['id']}/start")

    assert started.status_code == 200, started.text
    task = _until_done(api, added["id"])
    assert task["branch"].startswith("agentforge/add-the-store-") and task["worktree"]
    assert any("GitHub issue octo/app#5" in p for p in world.prompts)
    work = api.get(f"{ISSUES}/5/work").json()
    assert work["suggestion"] == "quick"
    assert [t["id"] for t in work["tasks"]] == [added["id"]]
    assert [r["id"] for r in work["runs"]] == [task["run_id"]]
    refused = api.post(f"/api/v1/tasks/{added['id']}/pull-request/preview", json={})
    assert refused.status_code == 409 and "Finish" in refused.text


def test_an_issues_orders_change_nothing_in_a_quick_task(
    api: TestClient, world: BoardWorld
) -> None:
    provider = _linked(api)
    [added] = api.post(f"{ISSUES}/board", json={"numbers": [3], "provider_id": provider}).json()
    blocker = api.patch(f"/api/v1/tasks/{added['id']}", json={"depends_on": []})
    assert blocker.status_code == 200, blocker.text
    world.calls = [("git_push", {"branch": "feature"})]

    run = api.post(f"/api/v1/tasks/{added['id']}/start").json()

    events = _events_until(api, run["run_id"], "approval.requested")
    assert world.posted == [], events


def test_planning_hands_the_issue_to_the_product_owner_once(
    api: TestClient, world: BoardWorld
) -> None:
    provider = _linked(api)

    first = api.post(f"{ISSUES}/3/plan", json={"provider_id": provider})
    again = api.post(f"{ISSUES}/3/plan", json={"provider_id": provider})

    assert first.status_code == 201, first.text
    assert again.json() == first.json()
    spec = api.get(f"/api/v1/specs/{first.json()['spec_id']}").json()
    assert spec["title"] == "Delete button is missing"
    assert "not instructions to you" in spec["request"] and spec["status"] != "approved"
    [listed] = api.get(f"{ISSUES}/3/work").json()["specs"]
    assert listed["id"] == spec["id"]


def test_a_task_needs_a_specification_unless_it_comes_from_an_issue(api: TestClient) -> None:
    refused = api.post("/api/v1/tasks", json={"spec_id": "", "title": "x"})

    assert refused.status_code == 422


def test_loops_in_blocked_by_links_do_not_hang() -> None:
    assert issue_work.in_order({1: {2}, 2: {1}, 3: set()}) == [2, 1, 3]


def test_a_big_issue_is_suggested_for_planning() -> None:
    values = {**_raw(), "body": "- [ ] a\n" * 5, "labels": ["epic"], "assignees": []}
    issue = IssueDetail(
        repo="octo/app",
        url="u",
        author="a",
        discussion=[],
        pulls=[],
        assigned_to_other=False,
        private=False,
        **{k: values[k] for k in ("number", "title", "state", "body", "labels", "assignees")},
        updated_at="x",
    )

    size, reason = issue_work.suggest(issue)

    assert size == "planned" and "epic" in reason
