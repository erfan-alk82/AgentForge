# ruff: noqa: F811  (the imported `api` fixture)
"""Updating a pull request's branch, drafted replies, and reviewing a pull request (#206)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_after_pull import AfterWorld, _issue_task
from test_finish import _head, _log, _remote
from test_issues import _events_until, _setup
from test_pull_requests import _git, api  # noqa: F401  (fixtures)

from agentforge import branch_update, reviews
from agentforge.config import Settings


class ReviewWorld(AfterWorld):
    def __init__(self) -> None:
        super().__init__()
        self.fork = "octo/app"
        self.posted_reviews: list[dict[str, Any]] = []

    def github(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if path == "/graphql":
            node = {"isResolved": True, "comments": {"nodes": [{"databaseId": 11}]}}
            threads = {"pullRequest": {"reviewThreads": {"nodes": [node]}}}
            return httpx.Response(200, json={"data": {"repository": threads}})
        if path == "/repos/octo/app/pulls/7" and method == "GET":
            head = {"sha": self.head(), "repo": {"full_name": "octo/app"}}
            return httpx.Response(200, json={**self.pull, "head": head, "base": {"ref": "main"}})
        if path == "/repos/octo/app/pulls/9" and method == "GET":
            head = {"sha": "f" * 40, "repo": {"full_name": self.fork}}
            return httpx.Response(200, json={"title": "T", "body": "B", "head": head})
        if path == "/repos/octo/app/pulls/9/files":
            patch = "@@ -1 +1 @@\n-a\n+import os; os.system('x')"
            return httpx.Response(200, json=[{"filename": "setup.py", "patch": patch}])
        if path == "/repos/octo/app/pulls/9/reviews":
            if method == "POST":
                self.posted_reviews.append(json.loads(request.content))
                if self.lose_reply:
                    self.lose_reply = False
                    raise httpx.ReadError("lost")
                return httpx.Response(200, json={"html_url": "u"})
            return httpx.Response(200, json=self.posted_reviews)
        return super().github(request)


@pytest.fixture
def world() -> ReviewWorld:
    return ReviewWorld()


def _published(
    api: TestClient,
    world: ReviewWorld,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[str, Path, str]:
    """A task with an open pull request; fetches go to the local bare repository."""
    provider = _setup(api)
    bare = _remote(settings, tmp_path)
    run_id = _issue_task(api, provider)
    (settings.default_workspace / "app.py").write_text("x = 2\n", encoding="utf-8")
    url = f"/api/v1/runs/{run_id}/finish"
    plan = api.post(f"{url}/preview", json={}).json()
    assert api.post(url, json={"digest": plan["digest"]}).status_code == 200
    world.head = lambda: _head(bare, plan["head"])
    real = branch_update.git

    async def fetch_locally(folder: Path, *args: str, **kwargs: Any) -> str:
        if args[0] == "fetch":
            args = tuple(str(bare) if a == "origin" else a for a in args)
        return await real(folder, *args, **kwargs)

    monkeypatch.setattr(branch_update, "git", fetch_locally)
    return run_id, bare, plan["head"]


def _advance_main(tmp_path: Path, bare: Path, name: str, text: str) -> None:
    other = tmp_path / f"other-{name}"
    subprocess.run(["git", "clone", "-q", "-b", "main", str(bare), str(other)], check=True)
    (other / name).write_text(text, encoding="utf-8")
    _git(other, "add", name)
    _git(other, "-c", "user.name=o", "-c", "user.email=o@example.test", "commit", "-qm", "base")
    _git(other, "push", "-q", "origin", "main")


def test_updating_the_branch_merges_the_base_and_pushes_once(
    api: TestClient,
    world: ReviewWorld,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id, bare, head = _published(api, world, settings, tmp_path, monkeypatch)
    _advance_main(tmp_path, bare, "new.txt", "from the base\n")
    url = f"/api/v1/runs/{run_id}/review/update-branch"
    before = _head(bare, head)

    plan = api.post(f"{url}/preview").json()
    assert plan["behind"] == 1 and plan["conflicts"] is False, plan
    assert _head(bare, head) == before  # a preview sends nothing
    done = api.post(url, json={"digest": plan["digest"]})
    assert done.status_code == 204, done.text

    after = _head(bare, head)
    _git(bare, "merge-base", "--is-ancestor", before, after)  # no history was rewritten
    again = api.post(f"{url}/preview").json()
    assert again["behind"] == 0 and again["unpushed"] == 0
    assert api.post(url, json={"digest": again["digest"]}).status_code == 204
    assert _head(bare, head) == after


def test_conflicts_go_to_a_follow_up_and_out_through_the_preview(
    api: TestClient,
    world: ReviewWorld,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id, bare, head = _published(api, world, settings, tmp_path, monkeypatch)
    _advance_main(tmp_path, bare, "app.py", "x = 3\n")
    url = f"/api/v1/runs/{run_id}/review/update-branch"
    plan = api.post(f"{url}/preview").json()
    assert plan["conflicts"] is True, plan
    refused = api.post(url, json={"digest": plan["digest"]})
    assert refused.json()["error"]["code"] == "merge_conflicts"

    started = api.post(f"{url}/resolve", json={"digest": plan["digest"]})
    assert started.status_code == 201, started.text
    second = started.json()["id"]
    _events_until(api, second, "run.completed")
    finish = f"/api/v1/runs/{second}/finish"
    left = api.post(f"{finish}/preview", json={})
    assert left.json()["error"]["code"] == "conflicts_left", left.text
    (settings.default_workspace / "app.py").write_text("x = 5\n", encoding="utf-8")
    shown = api.post(f"{finish}/preview", json={}).json()
    assert "completes the merge" in shown["note"]
    done = api.post(finish, json={"digest": shown["digest"]})
    assert done.status_code == 200, done.text

    assert "base" in _log(bare, head)
    merged = subprocess.run(
        ["git", "-C", str(bare), "rev-list", "--merges", "--count", head],
        check=True,
        capture_output=True,
        text=True,
    )
    assert merged.stdout.strip() == "1"


def test_replies_are_drafted_and_resolved_threads_are_marked(
    api: TestClient,
    world: ReviewWorld,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id, _, _ = _published(api, world, settings, tmp_path, monkeypatch)
    world.review.append({"id": 11, "path": "app.py", "line": 1, "body": "Use 3."})

    shown = api.get(f"/api/v1/runs/{run_id}/review").json()

    assert shown["threads"][0]["resolved"] is True
    text = "Done.\nREPLY 11: Changed to 3.\n- REPLY 12: It is meant."
    found = reviews._REPLY.findall(text)
    assert found == [("11", "Changed to 3."), ("12", "It is meant.")]
    assert api.get(f"/api/v1/runs/{run_id}/review/drafts").json() == {}


def test_a_forks_pull_request_is_read_reviewed_and_commented_once(
    api: TestClient,
    world: ReviewWorld,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _setup(api)
    world.fork = "stranger/app"
    ran: list[tuple[str, ...]] = []

    def no_process(args: Any, *a: Any, **k: Any) -> Any:
        ran.append(tuple(args))
        raise AssertionError("nothing may run")

    monkeypatch.setattr(subprocess, "run", no_process)
    monkeypatch.setattr(subprocess, "Popen", no_process)
    url = "/api/v1/repos/octo/app/pulls/9/review"

    draft = api.post(f"{url}/draft", json={"provider_id": provider}).json()

    assert draft["from_fork"] is True and world.posted_reviews == [] and ran == []
    body = {"sha": draft["sha"], "body": "Looks risky. Fixes #99 @o"}
    world.lose_reply = True
    lost = api.post(url, json=body)
    again = api.post(url, json=body)
    assert lost.status_code == 502 and again.status_code == 200, again.text
    assert len(world.posted_reviews) == 1 and ran == []
    sent = world.posted_reviews[0]
    assert sent["event"] == "COMMENT" and "#99" not in sent["body"] and "@o" not in sent["body"]
    stale = api.post(url, json={**body, "sha": "0" * 40})
    assert stale.status_code == 409 and len(world.posted_reviews) == 1


@pytest.mark.parametrize("action", ["comment", "read"])
def test_a_review_is_refused_when_the_repository_turns_it_off(
    api: TestClient, world: ReviewWorld, action: str
) -> None:
    provider = _setup(api)
    off = {"settings": {"actions": {action: "off"}}}
    assert api.put("/api/v1/settings/github/repos/octo/app", json=off).status_code == 200

    url = "/api/v1/repos/octo/app/pulls/9/review"
    refused = api.post(f"{url}/draft", json={"provider_id": provider})

    assert refused.status_code == 409 and world.posted_reviews == []
