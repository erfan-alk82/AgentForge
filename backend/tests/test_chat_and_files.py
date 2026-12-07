"""Chats with a model, and files given with a task (picked and uploaded)."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.chat_service import MAX_HISTORY_CHARS, bounded_history, make_title
from agentforge.config import Settings
from agentforge.models import ChatMessageRecord, utcnow
from agentforge.task_files import safe_name


class FakeModel:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.fail = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        if self.fail:
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        reply = f"echo: {body['messages'][-1]['content'][:40]}"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": reply}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            },
        )


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
def api(settings: Settings, model: FakeModel) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(model.handle))
    with TestClient(create_app(settings, http)) as client:
        yield client


def _provider(api: TestClient) -> str:
    body = {"name": "L", "kind": "openai_compatible", "base_url": "http://llm/v1", "model": "m"}
    return api.post("/api/v1/providers", json=body).json()["id"]


def test_chat_round_trip_titles_and_history(api: TestClient, model: FakeModel) -> None:
    chat = api.post("/api/v1/chats", json={"provider_id": _provider(api)}).json()

    first = api.post(f"/api/v1/chats/{chat['id']}/messages", json={"content": "Explain git rebase"})
    api.post(f"/api/v1/chats/{chat['id']}/messages", json={"content": "Shorter please"})
    detail = api.get(f"/api/v1/chats/{chat['id']}").json()

    assert first.status_code == 200 and first.json()["reply"]["content"].startswith("echo:")
    assert detail["title"] == "Explain git rebase"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][1]["input_tokens"] == 12
    sent = model.requests[-1]["messages"]
    assert sent[0]["role"] == "system" and len(sent) == 4, "history goes with each message"
    assert not model.requests[-1].get("tools"), "chats never offer tools"


def test_failed_reply_saves_nothing(api: TestClient, model: FakeModel) -> None:
    chat = api.post("/api/v1/chats", json={"provider_id": _provider(api)}).json()
    model.fail = True

    response = api.post(f"/api/v1/chats/{chat['id']}/messages", json={"content": "hi"})

    assert response.status_code == 502
    assert api.get(f"/api/v1/chats/{chat['id']}").json()["messages"] == []


def test_chat_rename_switch_model_and_delete(api: TestClient) -> None:
    first, second = _provider(api), _provider(api)
    chat = api.post("/api/v1/chats", json={"provider_id": first}).json()

    renamed = api.patch(
        f"/api/v1/chats/{chat['id']}", json={"title": "Plans", "provider_id": second}
    ).json()
    unknown = api.post("/api/v1/chats", json={"provider_id": "nope"})
    empty = api.post(f"/api/v1/chats/{chat['id']}/messages", json={"content": "   "})

    assert renamed["title"] == "Plans" and renamed["provider_id"] == second
    assert unknown.status_code == 404 and empty.status_code == 422
    assert api.delete(f"/api/v1/chats/{chat['id']}").status_code == 204
    assert api.get(f"/api/v1/chats/{chat['id']}").status_code == 404


def test_history_and_title_helpers() -> None:
    def msg(text: str) -> ChatMessageRecord:
        return ChatMessageRecord(
            id=text[:8], chat_id="c", role="user", content=text, created_at=utcnow()
        )

    big = [msg("x" * (MAX_HISTORY_CHARS // 2)) for _ in range(4)]
    assert len(bounded_history(big)) == 2
    assert len(bounded_history([msg("y" * (MAX_HISTORY_CHARS * 2))])) == 1, "keep the latest"
    assert make_title("a  b\nc") == "a b c" and make_title("z" * 100).endswith("…")


def _wait(api: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in ("completed", "failed", "cancelled"):
            return run
        time.sleep(0.02)
    raise AssertionError("run did not finish")


def test_task_files_are_saved_and_given_to_the_agent(
    api: TestClient, model: FakeModel, tmp_path: Path
) -> None:
    (tmp_path / "notes.md").write_bytes(b"remember the milk")
    upload = base64.b64encode(b"a,b\n1,2\n").decode()
    image = base64.b64encode(b"\x89PNG\x00\x01").decode()

    run = api.post(
        "/api/v1/runs",
        json={
            "task": "summarise",
            "provider_id": _provider(api),
            "workspace": str(tmp_path),
            "files": ["notes.md"],
            "uploads": [
                {"name": "../../data.csv", "content_base64": upload},
                {"name": "logo.png", "content_base64": image},
            ],
        },
    ).json()
    done = _wait(api, run["id"])

    picked, csv, png = done["files"]
    assert picked == "notes.md" and png.endswith("/logo.png")
    assert csv.startswith(".agentforge/uploads/") and csv.endswith("/data.csv")
    assert (tmp_path / csv).read_bytes() == b"a,b\n1,2\n"
    system = model.requests[-1]["messages"][0]["content"]
    assert "remember the milk" in system and "a,b" in system
    assert "logo.png\n(binary file" in system


def test_task_file_rules(api: TestClient, tmp_path: Path) -> None:
    provider = _provider(api)
    base = {"task": "t", "provider_id": provider, "workspace": str(tmp_path)}

    escape = api.post("/api/v1/runs", json={**base, "files": ["../outside.txt"]})
    missing = api.post("/api/v1/runs", json={**base, "files": ["nope.txt"]})
    bad = api.post(
        "/api/v1/runs", json={**base, "uploads": [{"name": "a", "content_base64": "%%%"}]}
    )

    assert escape.status_code == 403
    assert missing.status_code == 404
    assert bad.status_code == 400
    assert not (tmp_path / ".agentforge").exists(), "nothing is written when a request is invalid"


def test_safe_names() -> None:
    assert safe_name("../../etc/passwd") == "passwd"
    assert safe_name("C:\\x\\report final.pdf") == "report final.pdf"
    assert safe_name("...") == "file" and safe_name("a<b>.txt") == "a_b_.txt"
