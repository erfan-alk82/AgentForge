# ruff: noqa: F811  (the imported `api` fixture)
"""Around a task's pull request: step commits, saying work started, status, cleanup (#205)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_finish import FinishWorld, _head, _log, _remote
from test_issues import _events_until, _setup
from test_pull_requests import _git, api  # noqa: F401  (fixtures)

from agentforge import step_commits
from agentforge.config import Settings


class AfterWorld(FinishWorld):
    def __init__(self) -> None:
        super().__init__()
        self.pull: dict[str, Any] = {"state": "open", "merged": False}
        self.reviews: list[dict[str, Any]] = []
        self.sent: list[tuple[str, Any]] = []

    def github(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if path.endswith(("/assignees", "/labels")) and method == "POST":
            self.sent.append((path.rsplit("/", 1)[1], json.loads(request.content)))
            return httpx.Response(201, json={})
        if path == "/repos/octo/app/issues/3/comments" and method == "POST":
            self.comments.append(json.loads(request.content))
            if self.lose_reply:
                self.lose_reply = False
                raise httpx.ReadError("lost")
            return httpx.Response(201, json={})
        if path == "/repos/octo/app/pulls/7" and method == "GET":
            head = {"sha": self.head()}
            return httpx.Response(200, json={**self.pull, "head": head, "base": {"ref": "main"}})
        if path == "/repos/octo/app/pulls/7/reviews":
            return httpx.Response(200, json=self.reviews)
        if path.endswith("/check-runs"):
            run = {"id": 1, "name": "ci", "status": "completed", "conclusion": "success"}
            return httpx.Response(200, json={"total_count": 1, "check_runs": [run]})
        if path.endswith("/status"):
            return httpx.Response(200, json={"total_count": 0, "statuses": []})
        return super().github(request)


@pytest.fixture
def world() -> AfterWorld:
    return AfterWorld()


def _issue_task(api: TestClient, provider: str) -> str:
    body = {"task": "Do it", "provider_id": provider, "issues": [{"repo": "octo/app", "number": 3}]}
    run_id = api.post("/api/v1/runs", json=body).json()["id"]
    _events_until(api, run_id, "run.completed")
    return str(run_id)


def _branches(root: Path) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), "branch", "--list"], check=True, capture_output=True, text=True
    )
    return done.stdout


def test_saying_work_started_is_previewed_and_said_once(api: TestClient, world: AfterWorld) -> None:
    _setup(api)
    url = "/api/v1/repos/octo/app/issues/3/claim"
    nothing = api.post(f"{url}/preview", json={})
    chosen = {"comment": "Starting. Closes #99 @o", "assign": True, "label": "doing"}

    plan = api.post(f"{url}/preview", json=chosen).json()

    assert nothing.status_code == 409 and world.sent == [] and world.comments == []
    assert plan["assignee"] and "#99" not in plan["comment"] and "@o" not in plan["comment"]
    world.lose_reply = True
    lost = api.post(url, json={**chosen, "digest": plan["digest"]})
    again = api.post(url, json={**chosen, "digest": plan["digest"]})
    assert lost.status_code == 502 and again.status_code == 200, again.text
    assert len(world.comments) == 1
    assert ("labels", {"labels": ["doing"]}) in world.sent


@pytest.mark.parametrize(
    ("action", "chosen"),
    [("comment", {"comment": "Starting."}), ("open_issues", {"label": "doing"})],
)
def test_an_action_switched_off_is_not_sent(
    api: TestClient, world: AfterWorld, action: str, chosen: dict[str, str]
) -> None:
    _setup(api)
    off = {"settings": {"actions": {action: "off"}}}
    assert api.put("/api/v1/settings/github/repos/octo/app", json=off).status_code == 200

    refused = api.post("/api/v1/repos/octo/app/issues/3/claim/preview", json=chosen)

    assert refused.status_code == 409 and world.sent == [] and world.comments == []


def test_each_step_becomes_a_commit_when_chosen(
    api: TestClient, world: AfterWorld, settings: Settings, tmp_path: Path
) -> None:
    provider = _setup(api)
    bare = _remote(settings, tmp_path)
    run_id = _issue_task(api, provider)
    root = settings.default_workspace
    storage = api.app.state.services.storage  # type: ignore[attr-defined]
    assert api.portal is not None
    # What two finished steps would have left; a file of the first is gone in the second.
    (root / "scratch.txt").write_text("first\n", encoding="utf-8")
    api.portal.call(step_commits.record, storage, run_id, root)
    (root / "scratch.txt").unlink()
    (root / "app.py").write_text("x = 2\n", encoding="utf-8")
    api.portal.call(step_commits.record, storage, run_id, root)
    (root / "late.py").write_text("y = 1\n", encoding="utf-8")
    url = f"/api/v1/runs/{run_id}/finish"

    plan = api.post(f"{url}/preview", json={"per_step": True}).json()

    assert [files for _, _, files in plan["steps"]] == [["scratch.txt"], ["app.py", "scratch.txt"]]
    done = api.post(url, json={"per_step": True, "digest": plan["digest"]})
    assert done.status_code == 200, done.text
    assert _log(bare, plan["head"]).count("\n") == 4  # the base, two steps and the rest
    assert "(step 1/2)" in _log(bare, plan["head"])


def test_status_and_cleanup_after_the_merge(
    api: TestClient, world: AfterWorld, settings: Settings, tmp_path: Path
) -> None:
    provider = _setup(api)
    bare = _remote(settings, tmp_path)
    run_id = _issue_task(api, provider)
    root = settings.default_workspace
    (root / "app.py").write_text("x = 2\n", encoding="utf-8")
    url = f"/api/v1/runs/{run_id}/finish"
    plan = api.post(f"{url}/preview", json={}).json()
    assert api.post(url, json={"digest": plan["digest"]}).status_code == 200
    world.head = lambda: _head(bare, plan["head"])
    world.reviews.append({"state": "APPROVED", "user": {"login": "r"}})

    open_now = api.get(f"{url}/status").json()
    early = api.post(f"{url}/cleanup")

    assert open_now["state"] == "open" and open_now["checks"] == "passed"
    assert open_now["review"] == "approved" and open_now["issue_state"] == "open"
    assert early.status_code == 409 and early.json()["error"]["code"] == "not_merged"
    world.pull = {"state": "closed", "merged": True}
    (root / "app.py").write_text("x = 9\n", encoding="utf-8")
    kept = api.post(f"{url}/cleanup")
    assert kept.status_code == 409 and plan["head"] in _branches(root)
    _git(root, "checkout", "-q", "--", "app.py")
    _git(root, "branch", "-f", "main", "HEAD")
    for _ in range(2):  # asking twice is harmless
        cleaned = api.post(f"{url}/cleanup")
        assert cleaned.status_code == 204, cleaned.text
    assert plan["head"] not in _branches(root)
