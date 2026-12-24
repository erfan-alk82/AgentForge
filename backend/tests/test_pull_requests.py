"""Pull requests whose description is written from recorded evidence (#90)."""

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

from agentforge import pr_body
from agentforge.app import create_app
from agentforge.config import Settings

API = "https://api.github.test"
TOKEN = "ghp_testtoken1234567890abcdef"


def _redact() -> pr_body.Redactor:
    return pr_body.Redactor(
        secrets=("s3cret-value",), workspace="/srv/work/app", folders=("/home/sara",)
    )


@pytest.mark.parametrize(
    "private",
    [
        "s3cret-value",
        TOKEN,
        "sk-abcdefghijklmnop",
        "password=hunter2222",
        "Authorization: Bearer abcdefgh12345678",
        "http://10.0.0.5:8000/v1",
        "postgres://user:pw@db/x",
        "10.1.2.3:11434",
        "someone@example.test",
        "/home/sara/notes.txt",
        "/var/lib/agentforge/data.db",
        r"C:\Users\Sara Lee\project\a.py",
    ],
)
def test_private_values_are_taken_out(private: str) -> None:
    shown = _redact()(f"before {private} after")
    assert private not in shown and "before" in shown
    for part in ("hunter2222", "abcdefgh12345678", "Sara", "sara", "agentforge/data"):
        assert part not in shown


def test_the_workspace_reads_as_relative_and_relative_paths_stay() -> None:
    assert _redact()("/srv/work/app/tests/test_a.py") == "./tests/test_a.py"
    assert _redact()("tests/test_a.py::test_x passed") == "tests/test_a.py::test_x passed"


def test_text_cannot_mention_close_issues_or_leave_its_block() -> None:
    line = pr_body.inline("Fixes #12, GH-3 @octocat\n<img src=x> [a](b) `c`", _redact())
    assert "#12" not in line and "GH-3" not in line and "@octocat" not in line
    assert "<img" not in line and "\n" not in line and "[a]" not in line

    shown = pr_body.block("```\nclosed\n````\n@octocat closes #12", _redact())
    assert shown.startswith("`````text\n") and shown.endswith("\n`````")
    assert "@octocat" not in shown and "#12" not in shown


def test_only_the_end_of_long_output_is_kept() -> None:
    shown = pr_body.block("\n".join(f"line {n}" for n in range(500)), _redact())
    assert "line 499" in shown and "line 100\n" not in shown
    assert "earlier output left out" in shown


def _evidence(*tasks: pr_body.TaskEvidence, cost: pr_body.Cost) -> pr_body.Evidence:
    return pr_body.Evidence(
        spec_title="Delete",
        criteria=("An owner can delete.",),
        tasks=tasks,
        cost=cost,
        match="at abc",
    )


def test_what_is_missing_is_said() -> None:
    by_hand = pr_body.TaskEvidence("By hand", "done")
    unchecked = pr_body.TaskEvidence("Unchecked", "done", run_status="completed", checks=())
    waiting = pr_body.TaskEvidence("Later", "todo")
    body = pr_body.render(
        _evidence(by_hand, unchecked, waiting, cost=pr_body.Cost(why_unknown="no price")),
        _redact(),
    )
    assert "Marked done by hand: not checked, not reviewed." in body
    assert "no checks configured" in body and "- Review: not reviewed." in body
    assert "**Not done yet.**" in body and "cost unknown (no price)" in body


def test_a_failed_check_and_the_reviewers_model_are_plain() -> None:
    task = pr_body.TaskEvidence(
        "Build",
        "done",
        run_status="completed",
        checks=(pr_body.Check("test", "pytest -q", False, "Exit code: 1\nboom"),),
        review=pr_body.Review("approve", "Fine.", model="m1", independent=False),
    )
    body = pr_body.render(_evidence(task, cost=pr_body.Cost(usd=0.5)), _redact())
    assert "**a check failed**" in body and "boom" in body
    assert "**the same model that did the work**" in body and "about $0.5000" in body


def test_the_body_is_bounded() -> None:
    review = pr_body.Review("revise", "x" * 5000, issues=("y" * 5000,) * 50)
    task = pr_body.TaskEvidence("T" * 500, "done", run_status="completed", review=review)
    body = pr_body.render(_evidence(*[task] * 80, cost=pr_body.Cost()), _redact())
    assert len(body) <= pr_body.MAX_BODY_CHARS and "cut to fit" in body


# -- through the API ---------------------------------------------------------

SPEC_DRAFT = {
    "goal": "Owners can delete.",
    "acceptance_criteria": ["An owner can delete."],
    "tasks": [{"title": "Build delete", "detail": "Do it."}],
}


class World:
    """The model and GitHub, both faked."""

    def __init__(self) -> None:
        self.replies: list[Any] = [{"questions": []}, SPEC_DRAFT]
        self.tree = "unknown"
        self.opened: list[dict[str, Any]] = []
        self.edited: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.test":
            return self.github(request)
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        system = json.loads(request.content)["messages"][0]["content"]
        reply: Any = "Done."
        if "You did not write this change" in system:
            reply = {"verdict": "approve", "summary": "Fine. Closes #1", "issues": []}
        elif self.replies:
            reply = self.replies.pop(0)
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    def github(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        pull = {
            "number": 7,
            "state": "open",
            "html_url": "https://github.com/octo/app/pull/7",
            "head": {"ref": self.opened[0]["head"] if self.opened else ""},
            "base": {"ref": "main"},
        }
        if path == "/user":
            return httpx.Response(200, json={"login": "octo"})
        if path == "/repos/octo/app":
            return httpx.Response(200, json={"default_branch": "main"})
        if path.startswith("/repos/octo/app/commits/"):
            commit = {"tree": {"sha": self.tree}}
            return httpx.Response(200, json={"sha": "a" * 40, "commit": commit})
        if path == "/repos/octo/app/pulls" and method == "GET":
            return httpx.Response(200, json=[])
        if path == "/repos/octo/app/pulls" and method == "POST":
            self.opened.append(json.loads(request.content))
            return httpx.Response(201, json=pull)
        if path == "/repos/octo/app/pulls/7":
            if method == "PATCH":
                self.edited.append(json.loads(request.content))
            return httpx.Response(200, json=pull)
        return httpx.Response(404, json={"message": "Not Found"})


def _git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.test"]
    subprocess.run(["git", *identity, "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
def api(settings: Settings, world: World) -> Iterator[TestClient]:
    root = settings.default_workspace
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    (root / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "first")
    _git(root, "remote", "add", "origin", "https://github.com/octo/app.git")
    configured = Settings(**{**settings.__dict__, "github_api": API})
    http = httpx.AsyncClient(transport=httpx.MockTransport(world))
    with TestClient(create_app(configured, http)) as client:
        yield client


def _approved_spec(api: TestClient) -> None:
    body = {"name": "a", "kind": "openai_compatible", "base_url": "http://m.test/v1"}
    provider = api.post("/api/v1/providers", json={**body, "model": "a"}).json()["id"]
    assert api.put("/api/v1/integrations/github", json={"token": TOKEN}).status_code == 200
    asked = {"request": "Add delete", "provider_id": provider}
    url = f"/api/v1/specs/{api.post('/api/v1/specs', json=asked).json()['id']}"
    assert api.post(f"{url}/draft").status_code == 200
    assert api.post(f"{url}/approve").status_code == 200


def _finish(api: TestClient, world: World, title: str) -> str:
    """Start the task with that title and wait until it is done."""
    [task] = [t for t in api.get("/api/v1/tasks").json() if t["title"] == title]
    started = api.post(f"/api/v1/tasks/{task['id']}/start").json()
    deadline = time.monotonic() + 30
    while True:
        run = api.get(f"/api/v1/runs/{started['run_id']}").json()
        if run["status"] in ("completed", "failed", "cancelled"):
            break
        assert time.monotonic() < deadline, "run did not finish"
        time.sleep(0.02)
    assert run["status"] == "completed", run["error"]
    events = api.get(f"/api/v1/runs/{run['id']}/events.json").json()
    [evidence] = [e["data"] for e in events if e["type"] == "run.evidence"]
    world.tree = evidence["tree"]
    return task["id"]


def test_an_owner_reads_the_body_then_it_is_sent_unchanged(api: TestClient, world: World) -> None:
    project = "/api/v1/projects/default"
    changed = api.patch(project, json={"test_command": "python -V"})
    assert changed.json()["pr_granularity"] == "task"
    _approved_spec(api)
    task = _finish(api, world, "Write the acceptance tests")
    url = f"/api/v1/tasks/{task}/pull-request"

    response = api.post(f"{url}/preview", json={})
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["repo"] == "octo/app" and preview["base"] == "main"
    assert preview["head"].startswith("agentforge/write-the-acceptance-tests-")
    body = preview["body"]
    assert "An owner can delete." in body and "configured but did not run" in body
    assert "approved by a (**the same model that did the work**)" in body
    assert "cost unknown (a model has no configured price)" in body
    assert "holding exactly the files the latest run ended with" in body
    assert "Closes #1" not in body and "m.test" not in body and TOKEN not in body
    assert world.opened == []  # a preview changes nothing

    approved = {key: preview[key] for key in ("repo", "head", "base", "digest")}
    stale = api.post(url, json={**approved, "digest": "0" * 64})
    assert stale.status_code == 409 and world.opened == []

    sent = api.post(url, json=approved)
    assert sent.status_code == 200, sent.text
    assert sent.json() == {"number": 7, "url": sent.json()["url"], "updated": False}
    assert world.opened[0]["body"] == body and world.opened[0]["title"] == preview["title"]
    [saved] = [t for t in api.get("/api/v1/tasks").json() if t["id"] == task]
    assert saved["pr_url"] == "https://github.com/octo/app/pull/7"


def test_one_pull_request_per_spec_is_updated_as_tasks_finish(
    api: TestClient, world: World
) -> None:
    changed = api.patch("/api/v1/projects/default", json={"pr_granularity": "spec"})
    assert changed.json()["pr_granularity"] == "spec"
    _approved_spec(api)
    first = _finish(api, world, "Write the acceptance tests")

    def send(task: str) -> dict[str, Any]:
        url = f"/api/v1/tasks/{task}/pull-request"
        preview = api.post(f"{url}/preview", json={}).json()
        approved = {key: preview[key] for key in ("repo", "head", "base", "digest")}
        response = api.post(url, json=approved)
        assert response.status_code == 200, response.text
        return response.json()

    assert send(first)["updated"] is False
    assert world.opened[0]["head"].startswith("agentforge/spec-")
    assert "1 of 2 done" in world.opened[0]["body"]
    assert "**Not done yet.**" in world.opened[0]["body"]

    second = _finish(api, world, "Build delete")
    assert send(second)["updated"] is True
    assert len(world.opened) == 1 and "2 of 2 done" in world.edited[0]["body"]


def test_a_task_that_is_not_done_gets_no_pull_request(api: TestClient) -> None:
    _approved_spec(api)
    task = api.get("/api/v1/tasks").json()[0]["id"]
    response = api.post(f"/api/v1/tasks/{task}/pull-request/preview", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "task_not_done"
