"""The product-owner flow: clarification (#75)."""

from __future__ import annotations

import asyncio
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

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.models import TaskRecord, utcnow
from agentforge.storage import Storage

QUESTIONS = {"questions": [{"text": "Who may delete?", "choices": ["Owners", "Anyone"]}]}


class Model:
    """Answers each call with the next queued reply."""

    def __init__(self) -> None:
        self.replies: list[Any] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        reply = self.replies.pop(0) if self.replies else "Done."
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


@pytest.fixture
def model() -> Model:
    return Model()


@pytest.fixture
def api(settings: Settings, model: Model) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(model))
    with TestClient(create_app(settings, http)) as client:
        yield client


def create_spec(api: TestClient, request: str = "Add delete") -> dict[str, Any]:
    provider = {
        "name": "Mock",
        "kind": "openai_compatible",
        "base_url": "http://m/v1",
        "model": "m",
    }
    provider_id = api.post("/api/v1/providers", json=provider).json()["id"]
    body = {"request": request, "provider_id": provider_id}
    response = api.post("/api/v1/specs", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_missing_information_produces_questions_and_answers_reach_the_spec(
    api: TestClient, model: Model
) -> None:
    model.replies = [QUESTIONS, {"questions": []}]
    spec = create_spec(api)
    assert spec["status"] == "clarifying"
    assert spec["rounds"][0]["questions"][0]["text"] == "Who may delete?"

    url = f"/api/v1/specs/{spec['id']}/answers"
    assert api.post(url, json={"answers": [""]}).status_code == 400
    done = api.post(url, json={"answers": ["Owners"]}).json()

    assert done["status"] == "ready"
    assert "**Who may delete?** Owners" in done["content"]
    assert api.post(url, json={"answers": ["again"]}).status_code == 409


def test_the_rounds_are_bounded(api: TestClient, model: Model) -> None:
    model.replies = [QUESTIONS, QUESTIONS, QUESTIONS, QUESTIONS]
    spec = create_spec(api)
    for _ in range(3):
        answers = {"answers": ["Owners"]}
        spec = api.post(f"/api/v1/specs/{spec['id']}/answers", json=answers).json()
    assert spec["status"] == "ready"
    assert len(spec["rounds"]) == 3


def test_an_unusable_reply_is_not_read_as_no_questions(api: TestClient, model: Model) -> None:
    model.replies = ["I think it is fine."]
    provider = {"name": "M", "kind": "openai_compatible", "base_url": "http://m/v1", "model": "m"}
    provider_id = api.post("/api/v1/providers", json=provider).json()["id"]
    response = api.post("/api/v1/specs", json={"request": "x", "provider_id": provider_id})
    assert response.status_code == 502
    assert api.get("/api/v1/specs").json() == []


def git(workspace: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    done = subprocess.run(
        ["git", *identity, "-C", str(workspace), *args], capture_output=True, text=True, check=True
    )
    return done.stdout


def make_repository(workspace: Path) -> None:
    workspace.mkdir(exist_ok=True)
    git(workspace, "init", "-q")
    (workspace / "README.md").write_text("hello", encoding="utf-8")
    git(workspace, "add", "README.md")
    git(workspace, "commit", "-q", "-m", "first")


@pytest.mark.parametrize("step", ["draft", "prototype"])
def test_a_folder_without_git_is_refused_before_the_model_is_asked(
    api: TestClient, model: Model, step: str
) -> None:
    model.replies = [{"questions": []}, "unused"]
    spec = create_spec(api)

    refused = api.post(f"/api/v1/specs/{spec['id']}/{step}")

    assert refused.json()["error"]["code"] == "not_a_repository"
    assert model.replies == ["unused"]


def test_prototype_inherits_project_permissions(
    api: TestClient, model: Model, settings: Settings
) -> None:
    make_repository(settings.default_workspace)
    model.replies = [{"questions": []}]
    spec = create_spec(api)
    policy = {"files": "auto", "commands": "off", "github": "ask"}
    assert api.put("/api/v1/settings/permissions", json=policy).status_code == 200
    built = api.post(f"/api/v1/specs/{spec['id']}/prototype").json()
    run = api.get(f"/api/v1/runs/{built['prototype_run_id']}").json()
    assert run["permissions"] == policy


def test_a_prototype_is_built_apart_and_discarded_with_the_feedback_kept(
    api: TestClient, model: Model, settings: Settings
) -> None:
    make_repository(settings.default_workspace)
    model.replies = [{"questions": []}]
    spec = create_spec(api)

    built = api.post(f"/api/v1/specs/{spec['id']}/prototype")
    assert built.status_code == 200, built.text
    assert built.json()["status"] == "prototyping"
    assert "prototype/" in git(settings.default_workspace, "branch", "--list")

    run_url = f"/api/v1/runs/{built.json()['prototype_run_id']}"
    deadline = time.monotonic() + 10
    while api.get(run_url).json()["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.02)
    url = f"/api/v1/specs/{spec['id']}/feedback"
    done = api.post(url, json={"feedback": "Too many buttons."})

    assert done.status_code == 200, done.text
    assert done.json()["status"] == "ready"
    assert "Too many buttons." in done.json()["content"]
    assert "prototype/" not in git(settings.default_workspace, "branch", "--list")
    assert not (settings.data_dir / "prototypes" / spec["id"]).exists()


DRAFT = {
    "goal": "Let owners delete.",
    "acceptance_criteria": ["A member cannot delete."],
    "tasks": [
        {"title": "API", "detail": "Add the route."},
        {"title": "UI", "detail": "Add the button.", "depends_on": [1]},
    ],
}


def draft_spec(api: TestClient, model: Model, workspace: Path) -> dict[str, Any]:
    make_repository(workspace)
    model.replies = [{"questions": []}, DRAFT]
    spec = create_spec(api)
    response = api.post(f"/api/v1/specs/{spec['id']}/draft")
    assert response.status_code == 200, response.text
    return response.json()


def test_the_spec_is_committed_with_tests_first_and_versioned(
    api: TestClient, model: Model, settings: Settings
) -> None:
    workspace = settings.default_workspace
    spec = draft_spec(api, model, workspace)

    assert spec["status"] == "drafted" and spec["version"] == 1
    assert spec["path"].startswith("docs/specs/")
    text = (workspace / spec["path"]).read_text(encoding="utf-8")
    assert "- [ ] A member cannot delete." in text
    assert [t["title"] for t in spec["draft"]["tasks"]] == [
        "Write the acceptance tests",
        "API",
        "UI",
    ]
    assert [t["depends_on"] for t in spec["draft"]["tasks"]] == [[], [1], [1, 2]]
    assert git(workspace, "status", "--porcelain") == ""

    url = f"/api/v1/specs/{spec['id']}/content"
    edited = api.put(url, json={"content": "# Changed"}).json()
    assert edited["version"] == 2
    assert git(workspace, "log", "--format=%s", "-1").strip() == "spec: Add delete (v2)"


def test_tasks_are_routed_by_what_they_touch(
    api: TestClient, model: Model, settings: Settings
) -> None:
    make_repository(settings.default_workspace)
    tasks = [
        {"title": "One", "files": ["app/users.py"]},
        {"title": "Across", "files": ["app/users.py", "web/Users.tsx"]},
    ]
    model.replies = [{"questions": []}, {**DRAFT, "tasks": tasks}]
    spec = create_spec(api)
    url = f"/api/v1/specs/{spec['id']}"
    assert api.post(f"{url}/draft").status_code == 200
    assert api.post(f"{url}/approve").status_code == 200

    routed = {t["title"]: t for t in api.get("/api/v1/tasks").json()}

    assert routed["One"]["tier"] == "mid"
    assert routed["Across"]["tier"] == "strong"
    assert routed["Across"]["tier_reason"] == "cross-module change: app, web"


def test_no_work_starts_until_the_owner_approves_the_current_text(
    api: TestClient, model: Model, settings: Settings
) -> None:
    workspace = settings.default_workspace
    spec = draft_spec(api, model, workspace)
    url = f"/api/v1/specs/{spec['id']}"

    refused = api.post(f"{url}/implement")
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "spec_not_approved"
    assert api.post(f"{url}/approve").json()["status"] == "approved"

    (workspace / spec["path"]).write_text("# Something else\n", encoding="utf-8")
    changed = api.post(f"{url}/implement")
    assert changed.json()["error"]["code"] == "spec_changed"
    assert api.get(url).json()["status"] == "drafted"

    api.post(f"{url}/approve")
    assert api.post(f"{url}/implement").status_code == 201


def test_only_unblocked_tasks_are_offered(
    api: TestClient, model: Model, settings: Settings
) -> None:
    spec = draft_spec(api, model, settings.default_workspace)
    assert api.get("/api/v1/tasks").json() == []
    api.post(f"/api/v1/specs/{spec['id']}/approve")

    tasks = api.get("/api/v1/tasks").json()
    assert [t["title"] for t in tasks] == ["Write the acceptance tests", "API", "UI"]
    ready = api.get("/api/v1/tasks", params={"ready": True}).json()
    assert [t["title"] for t in ready] == ["Write the acceptance tests"]
    blocked = api.post(f"/api/v1/tasks/{tasks[1]['id']}/start")
    assert blocked.json()["error"]["code"] == "task_not_ready"

    api.patch(f"/api/v1/tasks/{tasks[0]['id']}", json={"done": True})
    ready = api.get("/api/v1/tasks", params={"ready": True}).json()
    assert [t["title"] for t in ready] == ["API"]
    extra = {"spec_id": spec["id"], "title": "Docs", "depends_on": [tasks[1]["id"]]}
    assert api.post("/api/v1/tasks", json=extra).json()["ready"] is False


def test_of_two_racing_for_a_task_exactly_one_gets_it(tmp_path: Path) -> None:
    async def race() -> tuple[list[bool], str | None]:
        storage = Storage(tmp_path / "race.db")
        try:
            now = utcnow()
            task = TaskRecord(id="t", title="t", spec_id="s", created_at=now, updated_at=now)
            await storage.save_task(task)
            until = now + timedelta(minutes=5)
            won = await asyncio.gather(
                storage.claim_task("t", "runner-a", until),
                storage.claim_task("t", "runner-b", until),
            )
            # A later save from a stale copy must not undo the claim.
            await storage.save_task(task)
            held = await storage.get_task("t")
            assert held is not None
            return list(won), held.claimed_by
        finally:
            storage.close()

    won, holder = asyncio.run(race())
    assert sorted(won) == [False, True]
    assert holder == ("runner-a" if won[0] else "runner-b")


def test_a_lapsed_claim_can_be_taken_over(tmp_path: Path) -> None:
    async def take() -> bool:
        storage = Storage(tmp_path / "lapse.db")
        try:
            now = utcnow()
            task = TaskRecord(id="t", title="t", spec_id="s", created_at=now, updated_at=now)
            await storage.save_task(task)
            await storage.claim_task("t", "gone", now - timedelta(seconds=1))
            return await storage.claim_task("t", "next", now + timedelta(minutes=5))
        finally:
            storage.close()

    assert asyncio.run(take())
