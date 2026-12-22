"""The product-owner flow: clarification (#75)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings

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
