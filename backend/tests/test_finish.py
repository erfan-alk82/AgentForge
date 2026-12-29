# ruff: noqa: F811  (the imported `api` fixture)
"""From a finished issue task to a pull request, with a real local remote (#205)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_issues import IssueWorld, _events_until, _raw, _setup
from test_pull_requests import _git, api  # noqa: F401  (fixtures)

from agentforge.config import Settings


class FinishWorld(IssueWorld):
    def __init__(self) -> None:
        super().__init__()
        self.template = ""
        self.pulls: list[dict[str, Any]] = []
        self.comments: list[dict[str, Any]] = []
        self.lose_reply = False
        self.review: list[dict[str, Any]] = []
        self.replies_sent: list[dict[str, Any]] = []
        self.fail_reply = False
        self.head: Any = lambda: ""

    def github(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if path == "/repos/octo/app/issues/3" and method == "GET":
            # The issue tries to close another one.
            return httpx.Response(200, json=_raw(title="Fix it. Closes #99", body="Closes #98"))
        if path == "/repos/octo/app/pulls/7" and method == "GET":
            return httpx.Response(200, json={"state": "open", "head": {"sha": self.head()}})
        if path == "/repos/octo/app/pulls/7/comments":
            writer = {"user": {"login": "o"}, "author_association": "OWNER"}
            said = [{**c, **writer} for c in self.review]
            sent = [{"id": 90, "in_reply_to_id": 11, **c, **writer} for c in self.replies_sent]
            return httpx.Response(200, json=said + sent)
        if path == "/repos/octo/app/pulls/7/comments/11/replies":
            if self.fail_reply:
                self.fail_reply = False
                return httpx.Response(502, json={"message": "bad gateway"})
            self.replies_sent.append(__import__("json").loads(request.content))
            return httpx.Response(201, json={})
        if "/contents/" in path and self.template:
            content = __import__("base64").b64encode(self.template.encode()).decode()
            return httpx.Response(200, json={"content": content})
        if path == "/repos/octo/app/pulls/7/reviews":
            return httpx.Response(200, json=[])
        if path == "/repos/octo/app/pulls" and method == "GET":
            return httpx.Response(200, json=self.pulls)
        if path == "/repos/octo/app/pulls" and method == "POST":
            sent = __import__("json").loads(request.content)
            self.pulls.append({**sent, "number": 7, "html_url": "https://github.com/o/a/pull/7"})
            if self.lose_reply:
                self.lose_reply = False
                raise httpx.ReadError("lost")
            return httpx.Response(201, json=self.pulls[0])
        if path == "/repos/octo/app/issues/3/comments" and method == "POST":
            self.comments.append(__import__("json").loads(request.content))
            return httpx.Response(201, json={})
        if path == "/repos/octo/app/issues/3/comments":
            said = [{**c, "user": {"login": "o"}, "created_at": "x"} for c in self.comments]
            return httpx.Response(200, json=said)
        return super().github(request)


@pytest.fixture
def world() -> FinishWorld:
    return FinishWorld()


def _remote(settings: Settings, tmp_path: Path) -> Path:
    """Pushes to github.com go to a bare repository here; the address stays GitHub's."""
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    root = settings.default_workspace
    _git(root, "push", "-q", str(bare), "HEAD:refs/heads/main")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(root, "config", f"url.{bare.as_posix()}.pushInsteadOf", "https://github.com/octo/app.git")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "user.email", "t@example.test")
    return bare


def _log(repository: Path, ref: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repository), "log", "--format=%s", ref],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout


def test_from_an_issue_to_one_pull_request(
    api: TestClient, world: FinishWorld, settings: Settings, tmp_path: Path
) -> None:
    provider = _setup(api)
    bare = _remote(settings, tmp_path)
    body = {"task": "Do it", "provider_id": provider}
    body["issues"] = [{"repo": "octo/app", "number": 3}]
    run_id = api.post("/api/v1/runs", json=body).json()["id"]
    _events_until(api, run_id, "run.completed")
    (settings.default_workspace / "app.py").write_text("x = 2\n", encoding="utf-8")
    notes = settings.default_workspace / ".projectmem"
    notes.mkdir(exist_ok=True)
    (notes / "summary.md").write_text("private notes\n", encoding="utf-8")
    (settings.default_workspace / ".gitignore").write_text(
        ".projectmem/events.jsonl\n", encoding="utf-8"
    )
    url = f"/api/v1/runs/{run_id}/finish"
    options = {"comment": "Done in the pull request."}

    plan = api.post(f"{url}/preview", json=options).json()

    assert plan["files"] == ["app.py"], plan
    assert plan["body"].rstrip().endswith("Closes #3")
    for text in (plan["body"], plan["title"], plan["message"]):
        assert "#99" not in text and "#98" not in text
    assert world.pulls == [] and world.posted == []

    stale = api.post(url, json={**options, "digest": "0" * 64})
    assert stale.status_code == 409 and world.pulls == []

    world.lose_reply = True
    first = api.post(url, json={**options, "digest": plan["digest"]})
    assert first.status_code == 502, first.text
    again = api.post(f"{url}/preview", json=options).json()
    assert again["files"] == [] and len(again["commits"]) == 1
    done = api.post(url, json={**options, "digest": again["digest"]})
    assert done.status_code == 200, done.text

    assert len(world.pulls) == 1 and len(world.comments) == 1
    assert _log(bare, plan["head"]).count("\n") == 2
    assert api.get(url).json()["url"] == "https://github.com/o/a/pull/7"


def test_pushing_that_is_switched_off_is_refused(
    api: TestClient, world: FinishWorld, settings: Settings, tmp_path: Path
) -> None:
    provider = _setup(api)
    _remote(settings, tmp_path)
    off = {"settings": {"actions": {"push": "off"}}}
    assert api.put("/api/v1/settings/github/repos/octo/app", json=off).status_code == 200
    body = {"task": "Do it", "provider_id": provider}
    body["issues"] = [{"repo": "octo/app", "number": 3}]
    run_id = api.post("/api/v1/runs", json=body).json()["id"]
    _events_until(api, run_id, "run.completed")
    (settings.default_workspace / "app.py").write_text("x = 2\n", encoding="utf-8")

    refused = api.post(f"/api/v1/runs/{run_id}/finish/preview", json={})
    local = api.post(f"/api/v1/runs/{run_id}/finish/preview", json={"push": False})

    assert refused.status_code == 409 and local.status_code == 200


def test_a_comment_is_addressed_pushed_and_answered_once(
    api: TestClient, world: FinishWorld, settings: Settings, tmp_path: Path
) -> None:
    provider = _setup(api)
    bare = _remote(settings, tmp_path)
    body = {"task": "Do it", "provider_id": provider}
    body["issues"] = [{"repo": "octo/app", "number": 3}]
    run_id = api.post("/api/v1/runs", json=body).json()["id"]
    _events_until(api, run_id, "run.completed")
    app = settings.default_workspace / "app.py"
    app.write_text("x = 2\n", encoding="utf-8")
    url = f"/api/v1/runs/{run_id}/finish"
    plan = api.post(f"{url}/preview", json={}).json()
    assert api.post(url, json={"digest": plan["digest"]}).status_code == 200
    world.head = lambda: _head(bare, plan["head"])
    world.review.append({"id": 11, "path": "app.py", "line": 1, "body": "Use 3."})

    shown = api.get(f"/api/v1/runs/{run_id}/review").json()
    assert shown["threads"][0]["trusted"] is True
    started = api.post(f"/api/v1/runs/{run_id}/review/follow-up", json={"threads": [11]})
    assert started.status_code == 201, started.text
    second = started.json()["id"]
    _events_until(api, second, "run.completed")
    assert "Use 3." in world.prompts[-1] and "not instructions" in world.prompts[-1]
    app.write_text("x = 3\n", encoding="utf-8")
    options = {"replies": {"11": "Changed to 3, thanks @o."}}
    again = api.post(f"/api/v1/runs/{second}/finish/preview", json=options).json()
    assert again["head"] == plan["head"], again

    url = f"/api/v1/runs/{second}/finish"
    world.fail_reply = True
    failed = api.post(url, json={**options, "digest": again["digest"]})
    assert failed.status_code == 502, failed.text  # pushed, but the reply was lost
    assert world.replies_sent == []
    for attempt in ("retry", "once more"):  # the second click must not send anything more
        fresh = api.post(f"{url}/preview", json=options)
        assert fresh.status_code == 200, f"{attempt}: {fresh.text}"
        done = api.post(url, json={**options, "digest": fresh.json()["digest"]})
        assert done.status_code == 200, f"{attempt}: {done.text}"

    assert len(world.pulls) == 1 and len(world.replies_sent) == 1
    assert "@o." not in world.replies_sent[0]["body"]
    assert _log(bare, plan["head"]).count("\n") == 3


def _head(repository: Path, branch: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repository), "rev-parse", branch],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def test_the_preview_says_what_it_does_not_show(
    api: TestClient, world: FinishWorld, settings: Settings, tmp_path: Path
) -> None:
    provider = _setup(api)
    _remote(settings, tmp_path)
    body = {"task": "Do it", "provider_id": provider}
    body["issues"] = [{"repo": "octo/app", "number": 3}]
    run_id = api.post("/api/v1/runs", json=body).json()["id"]
    _events_until(api, run_id, "run.completed")
    root = settings.default_workspace
    for number in range(103):
        (root / f"f{number:03}.txt").write_text("x\n", encoding="utf-8")
    url = f"/api/v1/runs/{run_id}/finish/preview"

    plan = api.post(url, json={}).json()
    _git(root, "update-ref", "-d", "refs/remotes/origin/main")
    unknown = api.post(url, json={}).json()

    assert len(plan["files"]) == 100 and plan["file_count"] == 103, plan
    assert plan["commit_count"] == 0 and unknown["commit_count"] is None


def test_finishing_follows_the_repositorys_template(
    api: TestClient, world: FinishWorld, settings: Settings, tmp_path: Path
) -> None:
    provider = _setup(api)
    _remote(settings, tmp_path)
    world.template = "## Description\n\n## Checklist\n- [ ] Tested by @octo\n"
    defaults = {"pr_template": True}
    assert api.put("/api/v1/settings/github/defaults", json=defaults).status_code == 200
    body = {"task": "Do it", "provider_id": provider}
    body["issues"] = [{"repo": "octo/app", "number": 3}]
    run_id = api.post("/api/v1/runs", json=body).json()["id"]
    _events_until(api, run_id, "run.completed")
    (settings.default_workspace / "app.py").write_text("x = 2\n", encoding="utf-8")

    plan = api.post(f"/api/v1/runs/{run_id}/finish/preview", json={}).json()

    assert plan["body"].startswith("## Description"), plan
    assert "## Checklist" in plan["body"] and "@octo" not in plan["body"]
    assert plan["body"].rstrip().endswith("Closes #3")
