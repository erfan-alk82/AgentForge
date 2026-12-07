"""Streaming chat replies: OpenAI-compatible and Anthropic event formats."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings


def _sse(events: list[Any], done: bool = True) -> bytes:
    lines = [f"data: {json.dumps(e)}\n\n" for e in events]
    if done:
        lines.append("data: [DONE]\n\n")
    return "".join(lines).encode()


def _openai_chunks(*texts: str) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = [{"choices": [{"delta": {"content": t}}]} for t in texts]
    chunks.append({"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 4}})
    return chunks


class Server:
    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []
        self.mode = "ok"

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        headers = {"Content-Type": "text/event-stream"}
        if request.url.path.endswith("/v1/messages"):
            events = [
                {"type": "message_start", "message": {"usage": {"input_tokens": 7}}},
                {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Bon"}},
                {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "jour"}},
                {"type": "message_delta", "usage": {"output_tokens": 2}},
            ]
            return httpx.Response(200, content=_sse(events, done=False), headers=headers)
        if self.mode == "no_stream_options" and "stream_options" in body:
            return httpx.Response(400, json={"error": {"message": "unknown field"}})
        if self.mode == "fail":
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        return httpx.Response(200, content=_sse(_openai_chunks("Hel", "lo", "!")), headers=headers)


@pytest.fixture
def server() -> Server:
    return Server()


@pytest.fixture
def api(settings: Settings, server: Server) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(server.handle))
    with TestClient(create_app(settings, http)) as client:
        yield client


def _chat(api: TestClient, kind: str = "openai_compatible") -> str:
    base = "http://llm/v1" if kind == "openai_compatible" else "https://claude.test"
    provider = api.post(
        "/api/v1/providers",
        json={"name": "P", "kind": kind, "base_url": base, "model": "m", "api_key": "k-123456"},
    ).json()["id"]
    return api.post("/api/v1/chats", json={"provider_id": provider}).json()["id"]


def _events(api: TestClient, chat_id: str, content: str) -> list[tuple[str, dict[str, Any]]]:
    response = api.post(f"/api/v1/chats/{chat_id}/messages/stream", json={"content": content})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    for block in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def test_openai_stream_sends_pieces_then_saves(api: TestClient, server: Server) -> None:
    chat_id = _chat(api)

    events = _events(api, chat_id, "hi")

    deltas = [data["text"] for kind, data in events if kind == "delta"]
    kind, done = events[-1]
    assert deltas == ["Hel", "lo", "!"]
    assert kind == "done" and done["reply"]["content"] == "Hello!"
    assert done["reply"]["input_tokens"] == 9 and done["reply"]["output_tokens"] == 4
    assert server.bodies[-1]["stream"] is True
    saved = api.get(f"/api/v1/chats/{chat_id}").json()["messages"]
    assert [m["content"] for m in saved] == ["hi", "Hello!"]


def test_stream_error_saves_nothing(api: TestClient, server: Server) -> None:
    chat_id = _chat(api)
    server.mode = "fail"

    events = _events(api, chat_id, "hi")

    [(kind, data)] = events
    assert kind == "error" and data["code"] == "provider_auth" and "401" in data["message"]
    assert api.get(f"/api/v1/chats/{chat_id}").json()["messages"] == []


def test_retries_without_stream_options(api: TestClient, server: Server) -> None:
    chat_id = _chat(api)
    server.mode = "no_stream_options"

    events = _events(api, chat_id, "hi")

    assert events[-1][0] == "done"
    assert "stream_options" not in server.bodies[-1]


def test_anthropic_stream(api: TestClient) -> None:
    chat_id = _chat(api, "anthropic")

    events = _events(api, chat_id, "salut")

    assert [d["text"] for k, d in events if k == "delta"] == ["Bon", "jour"]
    reply = events[-1][1]["reply"]
    assert reply["content"] == "Bonjour"
    assert (reply["input_tokens"], reply["output_tokens"]) == (7, 2)


def test_stream_unknown_chat_is_404(api: TestClient) -> None:
    response = api.post("/api/v1/chats/nope/messages/stream", json={"content": "hi"})
    assert response.status_code == 404
