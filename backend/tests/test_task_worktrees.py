"""A worktree per tracked task, and one writer per file (#86)."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge import task_worktrees
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.errors import AppError

TESTS = "Write the acceptance tests"
BRANCH = "agentforge/thing-123456"


def _git(root: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.test"]
    done = subprocess.run(
        ["git", *identity, "-C", str(root), *args], check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


def _repository(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    (root / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "first")
    return root


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (["a.py"], ["b.py"], False),
        (["src/a.py"], ["src/b.py"], False),
        (["a.py"], ["./A.py"], True),
        (["src/"], ["src/a.py"], True),
        ([r"src\a.py"], ["src/a.py"], True),
        ([], ["a.py"], True),
        (["src/*.py"], ["b.py"], True),
        (["."], ["b.py"], True),
        (["../x.py"], ["b.py"], True),
    ],
)
def test_overlap(first: list[str], second: list[str], expected: bool) -> None:
    assert task_worktrees.overlap(first, second) is expected
    assert task_worktrees.overlap(second, first) is expected


def test_only_a_tracked_folder_gets_worktrees(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    root = _repository(tmp_path / "repo")
    (root / "scratch").mkdir()

    assert asyncio.run(task_worktrees.repository(plain)) is None
    assert asyncio.run(task_worktrees.repository(root / "scratch")) is None
    assert asyncio.run(task_worktrees.repository(root)) == (root / ".git").resolve()


def test_cleanup_refuses_to_lose_work(tmp_path: Path) -> None:
    root, data = _repository(tmp_path / "repo"), tmp_path / "data"
    target, folder = asyncio.run(task_worktrees.prepare(data, root, BRANCH, []))
    assert folder == target

    def remove(**options: bool) -> bool:
        return asyncio.run(task_worktrees.remove(data, root, target, BRANCH, **options))

    (target / "new.py").write_text("y = 2\n", encoding="utf-8")
    with pytest.raises(AppError) as refused:
        remove()
    assert refused.value.code == "worktree_uncommitted" and (target / "new.py").is_file()

    assert asyncio.run(task_worktrees.commit_work(target, BRANCH, "Add y")) is True
    with pytest.raises(AppError) as refused:
        remove()
    assert refused.value.code == "worktree_unpushed" and target.is_dir()

    assert remove(force=True) is True
    assert not target.exists() and _git(root, "branch", "--list", BRANCH) == ""


def test_a_deleted_folder_is_reopened_and_generated_files_stay_out(tmp_path: Path) -> None:
    root, data = _repository(tmp_path / "repo"), tmp_path / "data"
    (root / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "ignore")
    other = tmp_path / "other"
    _git(root, "worktree", "add", "-q", "-b", "mine", str(other))
    shutil.rmtree(other)  # as when its drive is unplugged: its record must survive
    target, _ = asyncio.run(task_worktrees.prepare(data, root, BRANCH, []))
    shutil.rmtree(target)

    asyncio.run(task_worktrees.prepare(data, root, BRANCH, []))
    for folder in ("__pycache__", "node_modules"):
        (target / folder).mkdir()
        (target / folder / "x").write_text("x", encoding="utf-8")

    assert asyncio.run(task_worktrees.commit_work(target, BRANCH, "Nothing")) is False
    assert "refs/heads/mine" in _git(root, "worktree", "list", "--porcelain")


def test_merged_work_is_cleaned_up_even_when_squashed(tmp_path: Path) -> None:
    root, data = _repository(tmp_path / "repo"), tmp_path / "data"
    target, _ = asyncio.run(task_worktrees.prepare(data, root, BRANCH, []))
    (target / "new.py").write_text("y = 2\n", encoding="utf-8")
    asyncio.run(task_worktrees.commit_work(target, BRANCH, "Add y"))
    _git(root, "merge", "-q", "--squash", BRANCH)
    _git(root, "commit", "-q", "-m", "squashed")

    assert asyncio.run(task_worktrees.remove(data, root, target, BRANCH)) is True
    assert not target.exists() and (root / "new.py").is_file()


def test_a_worktree_agentforge_did_not_make_is_left_alone(tmp_path: Path) -> None:
    root, mine = _repository(tmp_path / "repo"), tmp_path / "mine"
    _git(root, "worktree", "add", "-q", "-b", BRANCH, str(mine))

    with pytest.raises(AppError) as refused:
        asyncio.run(task_worktrees.remove(tmp_path / "data", root, mine, BRANCH, force=True))
    assert refused.value.code == "worktree_not_ours" and mine.is_dir()


# -- through the API ---------------------------------------------------------


def _task(title: str, *files: str, depends_on: tuple[int, ...] = ()) -> dict[str, Any]:
    return {"title": title, "detail": "Do it.", "files": list(files), "depends_on": depends_on}


DRAFT = {
    "goal": "Two modules.",
    "acceptance_criteria": ["Both exist."],
    "tasks": [
        _task("Add one", "one.py"),
        _task("Add two", "two.py"),
        _task("Change one", "one.py"),
        _task("Anything"),
        _task("Use one", "use.py", depends_on=(1,)),
    ],
}
WRITES = {"Add one": "one.py", "Add two": "two.py"}


class Model:
    """Plans, then has the executor of "Add one" and "Add two" write their file."""

    def __init__(self) -> None:
        self.replies: list[Any] = [{"questions": []}, DRAFT]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        body = json.loads(request.content)
        messages = body["messages"]
        tools = {tool["function"]["name"] for tool in body.get("tools") or []}
        asked = json.dumps(messages)
        name = next((f for title, f in WRITES.items() if f"Task: {title}" in asked), None)
        if name and "write_file" in tools and not any(m["role"] == "tool" for m in messages):
            arguments = json.dumps({"path": name, "content": "done = True\n"})
            call = {"id": "w", "type": "function"}
            call["function"] = {"name": "write_file", "arguments": arguments}
            message: dict[str, Any] = {"content": "", "tool_calls": [call]}
        else:
            reply = self.replies.pop(0) if self.replies else "Done."
            message = {"content": reply if isinstance(reply, str) else json.dumps(reply)}
        return httpx.Response(200, json={"choices": [{"message": message}]})


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    _repository(settings.default_workspace)
    http = httpx.AsyncClient(transport=httpx.MockTransport(Model()))
    with TestClient(create_app(settings, http)) as client:
        body = {"name": "a", "kind": "openai_compatible", "base_url": "http://m.test/v1"}
        provider = client.post("/api/v1/providers", json={**body, "model": "a"}).json()["id"]
        asked = {"request": "Add modules", "provider_id": provider}
        url = f"/api/v1/specs/{client.post('/api/v1/specs', json=asked).json()['id']}"
        assert client.post(f"{url}/draft").status_code == 200
        assert client.post(f"{url}/approve").status_code == 200
        yield client


def _get(api: TestClient, title: str) -> dict[str, Any]:
    [task] = [t for t in api.get("/api/v1/tasks").json() if t["title"] == title]
    return task


def _start(api: TestClient, title: str) -> httpx.Response:
    return api.post(f"/api/v1/tasks/{_get(api, title)['id']}/start")


def _until(check: Any, awaited: str) -> Any:
    deadline = time.monotonic() + 30
    while not (found := check()):
        assert time.monotonic() < deadline, f"timed out waiting for {awaited}: {found!r}"
        time.sleep(0.02)
    return found


def _waiting(api: TestClient, run_id: str) -> str:
    """The id of the approval a run is waiting for."""
    pending = lambda: [  # noqa: E731
        a["id"]
        for a in api.get("/api/v1/approvals?status=pending").json()
        if a["run_id"] == run_id
    ]
    return _until(pending, f"an approval from {run_id}")[0]


def _completed(api: TestClient, run_id: str) -> dict[str, Any]:
    def ended() -> dict[str, Any] | None:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        return run if run["status"] in ("completed", "failed", "cancelled") else None

    run = _until(ended, f"run {run_id} to end")
    assert run["status"] == "completed", run["error"]
    return run


def _approve(api: TestClient, approval: str) -> None:
    decided = api.post(f"/api/v1/approvals/{approval}", json={"decision": "approve"})
    assert decided.status_code == 200, decided.text


def _finish_tests(api: TestClient) -> None:
    _completed(api, _start(api, TESTS).json()["run_id"])


def test_two_tasks_run_at_once_without_seeing_each_other(
    api: TestClient, settings: Settings
) -> None:
    home = settings.default_workspace
    _finish_tests(api)
    one, two = _start(api, "Add one").json(), _start(api, "Add two").json()
    first, second = _waiting(api, one["run_id"]), _waiting(api, two["run_id"])
    assert one["branch"] != two["branch"] and one["worktree"] != two["worktree"]

    _approve(api, first)
    _completed(api, one["run_id"])
    # The second is still running, and neither it nor the workspace has the first's file.
    assert api.get(f"/api/v1/runs/{two['run_id']}").json()["status"] == "awaiting_approval"
    assert not (Path(two["worktree"]) / "one.py").exists()
    assert not (home / "one.py").exists()

    _approve(api, second)
    run = _completed(api, two["run_id"])
    assert Path(run["workspace"]) == home.resolve()  # memory and history go by the workspace
    assert "one.py" in _git(home, "ls-tree", "--name-only", one["branch"]).split()
    assert "one.py" not in _git(home, "ls-tree", "--name-only", two["branch"]).split()
    assert _git(home, "status", "--porcelain", "--", "one.py", "two.py") == ""


def test_overlapping_or_unknown_files_wait(api: TestClient) -> None:
    _finish_tests(api)
    one = _start(api, "Add one").json()
    approval = _waiting(api, one["run_id"])

    for title in ("Change one", "Anything"):
        refused = _start(api, title)
        assert refused.status_code == 409, title
        assert refused.json()["error"]["code"] == "task_overlaps"
        assert _get(api, title)["status"] == "todo" and _get(api, title)["claimed_by"] is None

    _approve(api, approval)
    _completed(api, one["run_id"])
    assert _start(api, "Change one").status_code == 200


def test_a_task_starts_with_the_work_it_depends_on(api: TestClient) -> None:
    _finish_tests(api)
    one = _start(api, "Add one").json()
    _approve(api, _waiting(api, one["run_id"]))
    _completed(api, one["run_id"])

    after = _start(api, "Use one").json()

    assert (Path(after["worktree"]) / "one.py").is_file()
    _completed(api, after["run_id"])


def test_discarding_unmerged_work_takes_an_explicit_ok(api: TestClient, settings: Settings) -> None:
    home = settings.default_workspace
    _finish_tests(api)
    one = _start(api, "Add one").json()
    url = f"/api/v1/tasks/{one['id']}/worktree"
    approval = _waiting(api, one["run_id"])
    busy = api.delete(f"{url}?force=true")
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "worktree_busy"

    _approve(api, approval)
    _completed(api, one["run_id"])
    refused = api.delete(url)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "worktree_unpushed"
    assert Path(one["worktree"]).is_dir()

    discarded = api.delete(f"{url}?force=true")
    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["worktree"] == "" and discarded.json()["branch"] == ""
    assert not Path(one["worktree"]).exists()
    assert _git(home, "branch", "--list", one["branch"]) == ""


def test_a_merged_tasks_worktree_goes_when_the_next_task_starts(
    api: TestClient, settings: Settings
) -> None:
    _finish_tests(api)
    one = _start(api, "Add one").json()
    _approve(api, _waiting(api, one["run_id"]))
    _completed(api, one["run_id"])
    _git(settings.default_workspace, "merge", "-q", one["branch"])

    two = _start(api, "Add two").json()

    assert not Path(one["worktree"]).exists()
    assert _get(api, "Add one")["worktree"] == ""
    _approve(api, _waiting(api, two["run_id"]))
    _completed(api, two["run_id"])


def test_a_folder_without_git_works_as_before(api: TestClient, settings: Settings) -> None:
    (settings.default_workspace / ".git").rename(settings.default_workspace.parent / "moved")

    started = _start(api, TESTS).json()

    assert started["worktree"] == "" and started["branch"] == ""
    _completed(api, started["run_id"])
