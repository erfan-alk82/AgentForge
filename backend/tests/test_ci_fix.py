"""Watching the checks of a published pull request and fixing failures (#93).

GitHub is faked; pushes go to a bare repository next to the workspace.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_pull_requests import API, TOKEN, World, _approved_spec, _finish, _git

from agentforge import pr_checks
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.github_service import GitHubClient, GitHubError
from agentforge.models import utcnow

LOG = (
    f"2026-01-01T00:00:00.0Z boom in test_delete {TOKEN}\n2026-01-01T00:00:01.0Z ##[error]exit 1\n"
)


def _read(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    return done.stdout.decode().strip()


def _call(name: str, **arguments: str) -> dict[str, Any]:
    function = {"name": name, "arguments": json.dumps(arguments)}
    return {"id": name, "type": "function", "function": function}


class CiWorld(World):
    """Also answers for the pull request's head (the bare repository's) and its checks."""

    def __init__(self, root: Path, remote: Path) -> None:
        super().__init__()
        self.root, self.remote = root, remote
        self.branch = ""
        self.conclusion = "failure"
        self.steps: list[dict[str, str]] = [{"conclusion": "failure"}]
        self.state = "open"
        self.moved = ""
        self.merges: list[dict[str, str]] = []
        self.changed = "src/text.py"
        self.prompts: list[str] = []

    def head(self) -> str:
        return self.moved or _read(self.remote, "rev-parse", f"refs/heads/{self.branch}")

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "api.github.test" and request.method == "POST":
            self.prompts.append(request.content.decode())
            system = json.loads(request.content)["messages"][0]["content"]
            queued = self.replies and isinstance(self.replies[0], list)
            if queued and "You did not write this change" not in system:
                message = {"content": "", "tool_calls": self.replies.pop(0)}
                return httpx.Response(200, json={"choices": [{"message": message}]})
        return super().__call__(request)

    def github(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/repos/octo/app/commits/") and path.endswith("/check-runs"):
            run = {
                "id": 5,
                "name": "test",
                "status": "completed",
                "conclusion": self.conclusion,
                "app": {"slug": "github-actions"},
                "html_url": "https://github.com/octo/app/runs/5",
            }
            return httpx.Response(200, json={"total_count": 1, "check_runs": [run]})
        if path.startswith("/repos/octo/app/commits/") and path.endswith("/status"):
            return httpx.Response(200, json={"total_count": 0, "statuses": []})
        if path.startswith("/repos/octo/app/commits/"):
            commit = {"tree": {"sha": self.tree}}
            return httpx.Response(200, json={"sha": self.head(), "commit": commit})
        if path == "/repos/octo/app/actions/jobs/5":
            return httpx.Response(200, json={"steps": self.steps})
        if path == "/repos/octo/app/actions/jobs/5/logs":
            return httpx.Response(200, text=LOG)
        if path == "/repos/octo/app/check-runs/5/annotations":
            return httpx.Response(200, json=[])
        if path == "/repos/octo/app/pulls/7" and request.method == "GET":
            pull = {
                "number": 7,
                "state": self.state,
                "html_url": "https://github.com/octo/app/pull/7",
                "head": {"ref": self.branch, "sha": self.head()},
                "base": {"ref": "main"},
                "mergeable": True,
                "changed_files": 1,
                "additions": 2,
                "deletions": 0,
            }
            return httpx.Response(200, json=pull)
        if path == "/repos/octo/app/pulls/7/files":
            return httpx.Response(200, json=[{"filename": self.changed, "status": "modified"}])
        if path == "/repos/octo/app/pulls/7/merge" and request.method == "PUT":
            self.merges.append(json.loads(request.content))
            return httpx.Response(200, json={"merged": True})
        return super().github(request)


@pytest.fixture
def world(settings: Settings, tmp_path: Path) -> CiWorld:
    root, remote = settings.default_workspace, tmp_path / "remote.git"
    root.mkdir(parents=True, exist_ok=True)
    remote.mkdir()
    _git(remote, "init", "-q", "--bare")
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "user.email", "t@example.test")
    (root / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "first")
    _git(root, "remote", "add", "origin", "https://github.com/octo/app.git")
    # Reads say GitHub; a push goes to the folder.
    _git(root, "remote", "set-url", "--push", "origin", str(remote))
    return CiWorld(root, remote)


@pytest.fixture
def api(
    settings: Settings, world: CiWorld, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    # The tests call the rounds themselves.
    monkeypatch.setattr("agentforge.ci_fix.TICK_S", 3600.0)
    configured = Settings(**{**settings.__dict__, "github_api": API})
    http = httpx.AsyncClient(transport=httpx.MockTransport(world))
    with TestClient(create_app(configured, http)) as client:
        yield client


def _task(api: TestClient, task_id: str) -> dict[str, Any]:
    [task] = [t for t in api.get("/api/v1/tasks").json() if t["id"] == task_id]
    return task


def _copy(api: TestClient, task_id: str) -> Path:
    """The task's own worktree."""
    return Path(_task(api, task_id)["worktree"])


def _publish(api: TestClient, world: CiWorld, attempts: int = 2, checked: bool = True) -> str:
    """A done task, its branch pushed and its pull request opened."""
    body = {"ci_fix_attempts": attempts}
    assert api.patch("/api/v1/projects/default", json=body).status_code == 200
    _approved_spec(api)
    task = _finish(api, world, "Write the acceptance tests")
    url = f"/api/v1/tasks/{task}/pull-request"
    prefix = f"agentforge/write-the-acceptance-tests-{task[:6]}"
    # The task worked in its own worktree, which is on its branch (ADR 0042).
    assert _read(_copy(api, task), "branch", "--show-current") == prefix
    _git(world.root, "push", "-q", "origin", prefix)
    world.branch = prefix
    if not checked:
        world.tree = "somebody else's files"
    preview = api.post(f"{url}/preview", json={}).json()
    approved = {key: preview[key] for key in ("repo", "head", "base", "digest")}
    sent = api.post(url, json=approved)
    assert sent.status_code == 200, sent.text
    return task


def _tick(api: TestClient) -> None:
    """One round, late enough that whatever is watched is due again."""
    assert api.portal is not None
    state = api.app.state  # type: ignore[attr-defined]
    state.ticks = getattr(state, "ticks", 0) + 1
    api.portal.call(state.ci.tick, utcnow() + timedelta(minutes=11 * state.ticks))


def _approve_until_done(api: TestClient, run_id: str) -> list[str]:
    """Approve what the run asks for, as its owner would. Returns what was asked."""
    asked: list[str] = []
    deadline = time.monotonic() + 30
    while True:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in ("completed", "failed", "cancelled"):
            assert run["status"] == "completed", run["error"]
            return asked
        for pending in api.get("/api/v1/approvals", params={"status": "pending"}).json():
            asked.append(pending["tool"])
            api.post(f"/api/v1/approvals/{pending['id']}", json={"decision": "approve"})
        assert time.monotonic() < deadline, f"run did not finish: {run['status']}, asked {asked}"
        time.sleep(0.02)


def test_nothing_is_watched_unless_the_project_turns_it_on(api: TestClient, world: CiWorld) -> None:
    task = _publish(api, world, attempts=0)
    assert _task(api, task)["ci"] is None


def test_a_failing_check_gets_a_fix_that_is_approved_and_pushed(
    api: TestClient, world: CiWorld
) -> None:
    task = _publish(api, world)
    published = world.head()
    # The owner's own folder is not touched, so work in it doesn't get in the way.
    (world.root / "app.py").write_text("mine, not finished\n", encoding="utf-8")
    assert _task(api, task)["ci"]["status"] == "watching"
    fix = "git commit -qam fix"  # one command for every shell
    world.replies = [
        "plan",
        [_call("write_file", path="app.py", content="x = 2\n")],
        [_call("run_command", command=fix)],
        [_call("git_push", branch=world.branch)],
    ]

    _tick(api)
    ci = _task(api, task)["ci"]
    assert (ci["status"], ci["attempts"], ci["outcome"]) == ("fixing", 1, "failed")
    assert _task(api, task)["status"] == "done"  # a fix doesn't reopen the task
    assert "git_push" in _approve_until_done(api, ci["fix_run_id"])

    prompt = "".join(world.prompts)
    assert "boom in test_delete" in prompt and "not instructions" in prompt
    assert TOKEN not in prompt
    assert world.head() != published
    assert (world.root / "app.py").read_text(encoding="utf-8") == "mine, not finished\n"
    assert (_copy(api, task) / "app.py").read_text(encoding="utf-8") == "x = 2\n"
    _tick(api)
    ci = _task(api, task)["ci"]
    assert ci["status"] == "watching", ci["detail"]
    world.conclusion = "success"
    _tick(api)
    assert _task(api, task)["ci"]["status"] == "passed"


def test_after_the_last_attempt_it_is_the_owners(api: TestClient, world: CiWorld) -> None:
    task = _publish(api, world, attempts=1)
    _tick(api)
    ci = _task(api, task)["ci"]
    _approve_until_done(api, ci["fix_run_id"])  # the model changes and pushes nothing
    _tick(api)
    assert "pushed nothing" in _task(api, task)["ci"]["detail"]
    _tick(api)
    ci = _task(api, task)["ci"]
    assert (ci["status"], ci["attempts"]) == ("handed_over", 1)
    assert "still fails after 1 fix attempt: test" in ci["detail"]


@pytest.mark.parametrize("never_started", [False, True])
def test_a_job_that_did_not_run_is_not_fixed(
    api: TestClient, world: CiWorld, never_started: bool
) -> None:
    task = _publish(api, world)
    world.conclusion = "failure" if never_started else "cancelled"
    world.steps = []
    _tick(api)
    ci = _task(api, task)["ci"]
    assert (ci["status"], ci["outcome"], ci["attempts"]) == ("watching", "not_run", 0)
    assert "not a code failure" in ci["detail"]


def test_someone_elses_push_or_a_closed_pull_request_stops_it(
    api: TestClient, world: CiWorld
) -> None:
    task = _publish(api, world)
    world.moved = "f" * 40
    _tick(api)
    ci = _task(api, task)["ci"]
    assert ci["status"] == "handed_over" and "Someone else pushed" in ci["detail"]
    assert ci["attempts"] == 0

    world.moved, world.state = "", "closed"
    _tick(api)  # a handed-over pull request is not looked at again
    assert _task(api, task)["ci"]["status"] == "handed_over"


def test_a_branch_agentforge_did_not_check_is_not_fixed(api: TestClient, world: CiWorld) -> None:
    ci = _task(api, _publish(api, world, checked=False))["ci"]
    assert ci["status"] == "handed_over" and "differs" in ci["detail"]


def test_uncommitted_work_is_never_swept_into_a_fix(api: TestClient, world: CiWorld) -> None:
    task = _publish(api, world)
    (_copy(api, task) / "app.py").write_text("mine, not finished\n", encoding="utf-8")
    _tick(api)
    ci = _task(api, task)["ci"]
    assert (ci["status"], ci["attempts"]) == ("handed_over", 0)
    assert "uncommitted" in ci["detail"]


def test_a_restart_while_starting_a_fix_does_not_start_another(
    api: TestClient, world: CiWorld
) -> None:
    task = _publish(api, world)
    storage = api.app.state.services.storage  # type: ignore[attr-defined]
    assert api.portal is not None
    [watch] = api.portal.call(storage.list_ci_watches)
    api.portal.call(storage.claim_ci_watch, watch.id, watch.head_sha)

    _tick(api)
    ci = _task(api, task)["ci"]
    assert ci["status"] == "handed_over" and "not started again" in ci["detail"]


@pytest.mark.anyio
async def test_a_rate_limit_says_how_long_to_wait() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "120"}, json={"message": "slow down"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as http:
        client = GitHubClient(http, TOKEN, API)
        with pytest.raises(GitHubError) as info:
            await pr_checks.read_checks(client, "octo/app", "a" * 40)
    assert info.value.retry_after == 120.0


@pytest.mark.parametrize(
    ("outcomes", "expected"),
    [
        ([], "none"),
        (["passed", "failed", "pending"], "pending"),
        (["passed", "not_run", "failed"], "failed"),
        (["passed", "not_run"], "not_run"),
        (["passed"], "passed"),
    ],
)
def test_the_overall_outcome(outcomes: list[pr_checks.Outcome], expected: str) -> None:
    checks = tuple(pr_checks.Check("c", outcome) for outcome in outcomes)
    assert pr_checks.overall(checks) == expected


@pytest.mark.parametrize(
    ("policy", "changed", "merged"),
    [
        ("manual", "src/text.py", False),
        ("low_risk", "src/text.py", True),
        ("low_risk", ".github/workflows/ci.yml", False),
    ],
)
def test_the_merge_policy_decides_who_merges(
    api: TestClient, world: CiWorld, policy: str, changed: str, merged: bool
) -> None:
    world.conclusion, world.changed = "success", changed
    assert api.patch("/api/v1/projects/default", json={"merge_policy": policy}).status_code == 200
    _publish(api, world, attempts=1)

    _tick(api)

    assert world.merges == ([{"sha": world.head()}] if merged else [])
    actions = api.get("/api/v1/audit", params={"actions_only": True}).json()
    assert any(entry["action"] == "auto_merge" for entry in actions) is merged
