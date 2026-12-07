"""Optional LiteLLM adapter: requests, streaming, error mapping and API validation."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.providers import Message, ProviderError, ToolSpec
from agentforge.providers.litellm_adapter import LiteLLMProvider, litellm_available, map_error

REPLY = {
    "choices": [
        {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "id": "c1",
                        "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'},
                    }
                ],
            }
        }
    ],
    "usage": {"prompt_tokens": 11, "completion_tokens": 3},
}


class FakeCompletion:
    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._result = result
        self._error = error

    async def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return self._result


def _provider(completion: FakeCompletion, **kw: Any) -> LiteLLMProvider:
    options = {"model": "gemini/gemini-2.0-flash", "api_key": "sk-secret-123", "base_url": ""}
    return LiteLLMProvider(**{**options, **kw}, timeout_s=30, completion=completion)


@pytest.mark.anyio
async def test_chat_sends_openai_format_and_parses_tool_calls() -> None:
    completion = FakeCompletion(REPLY)
    tool = ToolSpec("read_file", "Read a file", {"type": "object", "properties": {}})

    turn = await _provider(completion, base_url="https://proxy.local").chat(
        [Message(role="user", content="hi")], [tool]
    )

    sent = completion.calls[0]
    assert sent["model"] == "gemini/gemini-2.0-flash" and sent["num_retries"] == 0
    assert sent["api_key"] == "sk-secret-123" and sent["api_base"] == "https://proxy.local"
    assert sent["tools"][0]["function"]["name"] == "read_file" and sent["tool_choice"] == "auto"
    assert turn.tool_calls[0].arguments == {"path": "a.txt"}
    assert (turn.usage.input_tokens, turn.usage.output_tokens) == (11, 3)


@pytest.mark.anyio
async def test_no_base_url_means_no_api_base() -> None:
    completion = FakeCompletion({"choices": [{"message": {"content": "ok"}}]})

    turn = await _provider(completion).chat([Message(role="user", content="hi")], [])

    assert "api_base" not in completion.calls[0] and turn.text == "ok"


@pytest.mark.anyio
async def test_stream_yields_text_then_usage() -> None:
    async def chunks() -> AsyncIterator[dict[str, Any]]:
        yield {"choices": [{"delta": {"content": "Hel"}}]}
        yield {"choices": [{"delta": {"content": "lo"}}]}
        yield {"choices": [], "usage": {"prompt_tokens": 4, "completion_tokens": 2}}

    completion = FakeCompletion(chunks())

    pieces = [c async for c in _provider(completion).stream([Message(role="user", content="x")])]

    assert [p.text for p in pieces if p.text] == ["Hel", "lo"]
    assert pieces[-1].usage is not None and pieces[-1].usage.output_tokens == 2
    assert completion.calls[0]["stream"] is True


class FakeAuthError(Exception):
    status_code = 401


class RateLimitError(Exception):
    status_code = 429


class Timeout(Exception):
    pass


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (FakeAuthError("bad key sk-secret-123"), "provider_auth"),
        (RateLimitError("slow down"), "provider_rate_limited"),
        (Timeout("too slow"), "provider_timeout"),
        (Exception("boom"), "provider_http_error"),
    ],
)
def test_errors_map_to_our_codes_without_the_key(exc: Exception, code: str) -> None:
    error = map_error(exc, secret="sk-secret-123")

    assert error.code == code
    assert "sk-secret-123" not in error.message


@pytest.mark.anyio
async def test_chat_wraps_library_errors() -> None:
    with pytest.raises(ProviderError) as caught:
        await _provider(FakeCompletion(error=FakeAuthError("nope"))).chat(
            [Message(role="user", content="hi")], []
        )

    assert caught.value.code == "provider_auth"


@pytest.mark.anyio
async def test_missing_library_explains_how_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "litellm", None)  # makes `import litellm` fail
    provider = LiteLLMProvider(model="m", api_key=None, base_url="", timeout_s=5)

    with pytest.raises(ProviderError) as caught:
        await provider.chat([Message(role="user", content="hi")], [])

    assert caught.value.code == "provider_unavailable"
    assert "uv sync --group litellm" in caught.value.message


def test_api_allows_an_empty_base_url_only_for_litellm(client: TestClient) -> None:
    base = {"name": "Gemini", "model": "gemini/gemini-2.0-flash"}

    litellm = client.post("/api/v1/providers", json={**base, "kind": "litellm"})
    openai = client.post("/api/v1/providers", json={**base, "kind": "openai_compatible"})
    bad_url = client.post(
        "/api/v1/providers", json={**base, "kind": "litellm", "base_url": "file:///etc/passwd"}
    )
    status = client.get("/api/v1/status").json()

    assert litellm.status_code == 201 and litellm.json()["base_url"] == ""
    assert openai.status_code == 422 and bad_url.status_code == 422
    assert status["litellm_available"] is litellm_available()


@pytest.mark.anyio
@pytest.mark.skipif(not litellm_available(), reason="optional LiteLLM group not installed")
async def test_real_litellm_round_trip_without_network() -> None:
    import litellm  # type: ignore[import-not-found]

    async def mocked(**kwargs: Any) -> Any:
        # LiteLLM's built-in mock: exercises its real request/response types offline.
        return await litellm.acompletion(**kwargs, mock_response="Hello from LiteLLM")

    provider = LiteLLMProvider(
        model="openai/gpt-4o-mini", api_key="sk-test", base_url="", timeout_s=30, completion=mocked
    )
    turn = await provider.chat([Message(role="user", content="hi")], [])
    pieces = [c.text async for c in provider.stream([Message(role="user", content="hi")]) if c.text]

    assert turn.text == "Hello from LiteLLM"
    assert "".join(pieces) == "Hello from LiteLLM"
