"""Protected acceptance tests and the independent reviewer (#89)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.acceptance import REJECTED, SpecGate, allowed_changes, only_marks_removed
from agentforge.agent.checks import VerificationError
from agentforge.agent.graph import GraphWorkflow, Stage
from agentforge.agent.loop import Decision
from agentforge.agent.roles import Member
from agentforge.agent.workspace import Workspace
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.models import SpecRecord, utcnow
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec
from agentforge.storage import SqliteStorage

TEST_PATH = "tests/test_delete.py"
MARK = '@pytest.mark.xfail(reason="not built yet (see the spec)")'
RECORDED = """import pytest


@pytest.mark.xfail(reason="not built yet (see the spec)")
def test_owner_can_delete():
    assert delete("owner")


def test_others_cannot():
    assert not delete("guest")
"""


@pytest.mark.parametrize(
    ("current", "permitted"),
    [
        (RECORDED, True),
        (RECORDED.replace(f"{MARK}\n", ""), True),
        (RECORDED.replace("import pytest\n", "").replace(f"{MARK}\n", ""), True),
        (RECORDED.replace('assert delete("owner")', "assert True"), False),
        (RECORDED.replace("def test_others", "@pytest.mark.xfail\ndef test_others"), False),
        (RECORDED.replace("def test_others", "@pytest.mark.skip\ndef test_others"), False),
        (RECORDED.replace("def test_others_cannot", "def _off"), False),
        (RECORDED + "\ntest_owner_can_delete = None\n", False),
        ("", False),
    ],
)
def test_only_expected_failure_marks_may_be_removed(current: str, permitted: bool) -> None:
    assert only_marks_removed(RECORDED, current) is permitted


def test_the_same_holds_for_vitest() -> None:
    recorded = 'it.fails("deletes", () => expect(remove()).toBe(true));\n'
    assert only_marks_removed(recorded, recorded.replace("it.fails", "it"))
    assert not only_marks_removed(recorded.replace("it.fails", "it"), recorded)
    assert not only_marks_removed(recorded, recorded.replace("it.fails", "it.skip"))


def test_the_spec_can_allow_changes() -> None:
    body = "# S\n\n## Test changes allowed\n\n- `tests/test_a.py`\n* tests/old/*\n"
    body += "\n## Request\n- x\n"
    assert allowed_changes(body) == ["tests/test_a.py", "tests/old/*"]
    assert allowed_changes("# S\n\n## Request\n- tests/test_a.py\n") == []


# -- a repository ------------------------------------------------------------


def _git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.test"]
    subprocess.run(["git", *identity, "-C", str(root), *args], check=True, capture_output=True)


def _repository(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "core.autocrlf", "false")
    (root / "app.py").write_text("def delete(who):\n    return False\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "first")
    return root


def _write(root: Path, text: str) -> None:
    (root / TEST_PATH).parent.mkdir(exist_ok=True)
    (root / TEST_PATH).write_text(text, encoding="utf-8", newline="\n")


def _spec(root: Path, body: str = "# Delete\n") -> SpecRecord:
    now = utcnow()
    return SpecRecord(
        id="spec1",
        title="Delete",
        request="Add delete",
        workspace=str(root),
        provider_id="p",
        status="approved",
        body=body,
        created_at=now,
        updated_at=now,
    )


async def _recorded(tmp_path: Path) -> tuple[SqliteStorage, Path]:
    """A repository whose acceptance test was written and recorded by the first task."""
    storage = SqliteStorage(tmp_path / "db.sqlite")
    root = _repository(tmp_path / "repo")
    gate = await SpecGate.open(storage, _spec(root), root, "write them", writes_tests=True)
    _write(root, RECORDED)
    assert await gate.violations() == []
    assert "Recorded 1 acceptance test file" in (await gate.finish() or "")
    return storage, root


@pytest.mark.anyio
async def test_recorded_tests_cannot_be_changed_deleted_or_hidden_in_a_commit(
    tmp_path: Path,
) -> None:
    storage, root = await _recorded(tmp_path)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "tests")
    gate = await SpecGate.open(storage, _spec(root), root, "build it")
    assert await gate.violations() == []

    weakened = RECORDED.replace('assert not delete("guest")', "pass")
    _write(root, weakened)
    [finding] = await gate.violations()
    assert TEST_PATH in finding and "changed in the workspace" in finding
    assert 'assert not delete("guest")' in await gate.details()

    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "cheat")
    _write(root, RECORDED)  # the file looks right again, the commit still carries the change
    [finding] = await gate.violations()
    assert "changed in a commit" in finding

    (root / TEST_PATH).unlink()
    [finding] = await gate.violations()
    assert "deleted" in finding


@pytest.mark.anyio
async def test_a_removed_mark_stays_removed_and_the_spec_may_allow_more(tmp_path: Path) -> None:
    storage, root = await _recorded(tmp_path)
    gate = await SpecGate.open(storage, _spec(root), root, "build it")
    done = RECORDED.replace(f"{MARK}\n", "")
    _write(root, done)
    assert await gate.violations() == []
    await gate.finish()

    _write(root, RECORDED)
    assert await gate.violations()

    allowing = _spec(root, f"# Delete\n\n## Test changes allowed\n\n- {TEST_PATH}\n")
    assert await (await SpecGate.open(storage, allowing, root, "t")).violations() == []
    # Running the test-writing task again doesn't reopen the recorded tests.
    again = await SpecGate.open(storage, _spec(root), root, "write them", writes_tests=True)
    assert await again.violations()


@pytest.mark.anyio
async def test_the_reviewer_material_is_the_spec_the_task_and_the_diff(tmp_path: Path) -> None:
    storage, root = await _recorded(tmp_path)
    gate = await SpecGate.open(storage, _spec(root, "# Delete for owners\n"), root, "build it")
    (root / "app.py").write_text("def delete(who):\n    return who == 'owner'\n", "utf-8")
    (root / "new.py").write_text("ADDED = 1\n", encoding="utf-8")
    material = await gate.material()
    assert material is not None
    assert "# Delete for owners" in material and "build it" in material
    assert "+    return who == 'owner'" in material and "+ADDED = 1" in material
    assert "test_others_cannot" not in material  # written before this run


@pytest.mark.anyio
async def test_a_folder_without_git_has_no_diff(tmp_path: Path) -> None:
    storage = SqliteStorage(tmp_path / "db.sqlite")
    gate = await SpecGate.open(storage, _spec(tmp_path), tmp_path, "t")
    assert await gate.material() is None and await gate.violations() == []
    assert "no diff" in await gate.notice()


@pytest.mark.anyio
async def test_a_diff_that_edits_the_tests_is_rejected_without_asking_a_model(
    tmp_path: Path,
) -> None:
    storage, root = await _recorded(tmp_path)
    gate = await SpecGate.open(storage, _spec(root), root, "build it")
    arguments = {"path": TEST_PATH, "content": "def test_ok():\n    pass\n"}
    cheat = ToolCall("w", "write_file", arguments)
    asked: list[str] = []
    events: list[tuple[str, dict[str, Any]]] = []

    class Worker:
        def __init__(self) -> None:
            self.turns = [AssistantTurn(text="", tool_calls=(cheat,))]

        async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
            asked.append(messages[1].content)
            return self.turns.pop(0) if self.turns else AssistantTurn(text="Done.")

    class Reviewer:
        async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
            raise AssertionError("the guard decides, not a model")

    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append((kind, data))

    async def approve(_: ToolCall) -> Decision:
        return Decision(approved=True)

    workflow = GraphWorkflow(
        [
            Stage("executor", "executor", "Coder", Member(Worker(), max_steps=4)),
            Stage("reviewer", "reviewer", "Reviewer", Member(Reviewer())),
        ],
        [("executor", "reviewer")],
        Workspace(root, max_output_chars=10_000, command_timeout_s=30),
        emit=emit,
        request_approval=approve,
        gate=gate,
    )
    with pytest.raises(VerificationError, match=TEST_PATH):
        await workflow.run("build it")

    reviews = [data for kind, data in events if kind == "review.completed"]
    assert len(reviews) == 2 and all(r["automatic"] for r in reviews)
    # The worker got one chance, with the findings and how to restore the file.
    assert "Apply this to restore them" in asked[-1] and TEST_PATH in asked[-1]


# -- choosing the reviewer ---------------------------------------------------

SPEC_DRAFT = {
    "goal": "Owners can delete.",
    "acceptance_criteria": ["An owner can delete."],
    "tasks": [{"title": "Build delete", "detail": "Do it."}],
}


class Model:
    def __init__(self) -> None:
        self.replies: list[Any] = []
        self.reviews: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        payload = json.loads(request.content)
        system = payload["messages"][0]["content"]
        reply: Any = "Done."
        if "You did not write this change" in system:
            self.reviews.append(payload)
            reply = {"verdict": "approve", "summary": "Fine.", "issues": []}
        elif self.replies:
            reply = self.replies.pop(0)
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


@pytest.mark.parametrize(
    ("models", "independent", "tampered"),
    [(["a"], False, False), (["a", "b"], True, False), (["a"], False, True)],
)
def test_a_spec_task_is_reviewed_on_its_diff_and_guarded(
    settings: Settings, models: list[str], independent: bool, tampered: bool
) -> None:
    model = Model()
    root = _repository(settings.default_workspace)
    http = httpx.AsyncClient(transport=httpx.MockTransport(model))
    with TestClient(create_app(settings, http)) as api:
        ids = []
        for name in models:
            body = {"name": name, "kind": "openai_compatible", "base_url": "http://m.test/v1"}
            ids.append(api.post("/api/v1/providers", json={**body, "model": name}).json()["id"])
        model.replies = [{"questions": []}, SPEC_DRAFT]
        body = {"request": "Add delete", "provider_id": ids[0]}
        spec = api.post("/api/v1/specs", json=body).json()
        url = f"/api/v1/specs/{spec['id']}"
        assert api.post(f"{url}/draft").status_code == 200
        assert api.post(f"{url}/approve").status_code == 200
        if tampered:  # an earlier attempt left a weakened test behind
            storage = api.app.state.services.storage  # type: ignore[attr-defined]
            saved = {"files": {TEST_PATH: {"text": RECORDED}}}
            assert api.portal is not None
            api.portal.call(storage.set_setting, f"acceptance:{spec['id']}", saved)
            _write(root, "def test_ok():\n    pass\n")

        run = api.post(f"{url}/implement").json()
        deadline = time.monotonic() + 20
        while run["status"] not in ("completed", "failed", "cancelled"):
            assert time.monotonic() < deadline, "run did not finish"
            time.sleep(0.02)
            run = api.get(f"/api/v1/runs/{run['id']}").json()
        events = api.get(f"/api/v1/runs/{run['id']}/events.json").json()
        assert api.portal is not None
        store = api.app.state.services.storage  # type: ignore[attr-defined]
        routed = api.portal.call(store.list_routing_records)

    if tampered:
        assert run["status"] == "failed" and run["error"].startswith(REJECTED)
        assert TEST_PATH in run["error"] and model.reviews == []
        return
    assert run["status"] == "completed", run["error"]
    [chosen] = [e["data"] for e in events if e["type"] == "review.model"]
    assert chosen["independent"] is independent
    assert chosen["model"] == models[-1]
    [review] = model.reviews
    assert review["model"] == models[-1] and "tools" not in review
    # The reviewer's calls count towards the run's routing telemetry (ADR 0032).
    assert models[-1] in {r.model for r in routed if not r.worker}
    assert "Approved specification:" in review["messages"][1]["content"]


def test_a_local_task_is_never_sent_to_a_remote_reviewer(tmp_path: Path) -> None:
    from agentforge.agents_service import AgentService
    from agentforge.models import ProviderKind, ProviderRecord
    from agentforge.provider_service import ProviderService

    def record(name: str, url: str) -> ProviderRecord:
        return ProviderRecord(
            id=name,
            name=name,
            kind=ProviderKind.OPENAI_COMPATIBLE,
            base_url=url,
            model=name,
            api_key=None,
            created_at=utcnow(),
        )

    local = record("local-a", "http://localhost:11434/v1")
    remote = record("remote-b", "https://api.example.test/v1")

    async def choose() -> None:
        storage = SqliteStorage(tmp_path / "db.sqlite")
        await storage.add_provider(local)
        await storage.add_provider(remote)
        async with httpx.AsyncClient() as client:
            agents = AgentService(storage, ProviderService(storage, client, 5))
            chosen, independent = await agents.independent_reviewer(
                local, [local], local.id, local_only=True
            )
            assert (chosen.id, independent) == ("local-a", False)
            chosen, independent = await agents.independent_reviewer(
                local, [local], local.id, local_only=False
            )
            assert (chosen.id, independent) == ("remote-b", True)

    asyncio.run(choose())
