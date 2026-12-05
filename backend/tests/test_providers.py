"""Provider adapter tests against a mocked HTTP transport (no real API calls)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from agentforge.providers.anthropic import AnthropicProvider
from agentforge.providers.base import Message, ProviderError, ToolCall, ToolSpec, post_json
from agentforge.providers.openai_compat import OpenAICompatibleProvider

TOOL = ToolSpec("read_file", "Read a file", {"type": "object", "properties": {}})


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _no_sleep(_: float) -> None:
    return None


@pytest.mark.anyio
async def test_openai_sends_tools_and_parses_tool_calls() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "c1",
                                    "type": "function",
                                    "function": {
                                        "name": "read_file",
                                        "arguments": '{"path": "a.txt"}',
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
        )

    provider = OpenAICompatibleProvider(
        _client(handler), base_url="https://api.test/v1/", model="m", api_key="sk-1", timeout_s=5
    )
    turn = await provider.chat([Message(role="user", content="hi")], [TOOL])

    assert seen["url"] == "https://api.test/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-1"
    assert seen["body"]["tools"][0]["function"]["name"] == "read_file"
    assert turn.tool_calls == (ToolCall("c1", "read_file", {"path": "a.txt"}),)


@pytest.mark.anyio
async def test_openai_serializes_tool_history() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "done"}}]})

    provider = OpenAICompatibleProvider(
        _client(handler), base_url="http://x/v1", model="m", api_key=None, timeout_s=5
    )
    history = [
        Message(role="assistant", tool_calls=(ToolCall("c1", "read_file", {"path": "a"}),)),
        Message(role="tool", content="hello", tool_call_id="c1"),
    ]
    turn = await provider.chat(history, [])

    assert turn.text == "done"
    assert seen["body"]["messages"][0]["tool_calls"][0]["function"]["arguments"] == '{"path": "a"}'
    assert seen["body"]["messages"][1] == {"role": "tool", "tool_call_id": "c1", "content": "hello"}
    assert "tools" not in seen["body"]


@pytest.mark.anyio
async def test_anthropic_groups_tool_results_and_extracts_system() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "content": [
                    {"type": "text", "text": "Reading."},
                    {"type": "tool_use", "id": "t9", "name": "read_file", "input": {"path": "b"}},
                ]
            },
        )

    provider = AnthropicProvider(
        _client(handler), base_url="https://api.anthropic.com", model="m", api_key="k", timeout_s=5
    )
    history = [
        Message(role="system", content="be careful"),
        Message(role="user", content="go"),
        Message(
            role="assistant",
            tool_calls=(ToolCall("a", "read_file", {}), ToolCall("b", "read_file", {})),
        ),
        Message(role="tool", content="1", tool_call_id="a"),
        Message(role="tool", content="2", tool_call_id="b"),
    ]
    turn = await provider.chat(history, [TOOL])

    body = seen["body"]
    assert seen["headers"]["x-api-key"] == "k"
    assert body["system"] == "be careful"
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert len(body["messages"][2]["content"]) == 2
    assert body["tools"][0]["input_schema"] == TOOL.parameters
    assert turn.text == "Reading."
    assert turn.tool_calls == (ToolCall("t9", "read_file", {"path": "b"}),)


def test_anthropic_requires_api_key() -> None:
    with pytest.raises(ProviderError) as info:
        AnthropicProvider(
            httpx.AsyncClient(), base_url="https://x", model="m", api_key=None, timeout_s=5
        )

    assert info.value.code == "provider_auth"


@pytest.mark.anyio
async def test_post_json_retries_rate_limit_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "1"}, json={"error": "slow down"})
        return httpx.Response(200, json={"ok": True})

    body = await post_json(
        _client(handler), "http://x", headers={}, payload={}, timeout_s=1, sleep=_no_sleep
    )

    assert body == {"ok": True}
    assert calls["n"] == 2


@pytest.mark.anyio
async def test_post_json_does_not_retry_auth_errors() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    with pytest.raises(ProviderError) as info:
        await post_json(
            _client(handler), "http://x", headers={}, payload={}, timeout_s=1, sleep=_no_sleep
        )

    assert info.value.code == "provider_auth"
    assert "bad key" in info.value.message
    assert calls["n"] == 1


@pytest.mark.anyio
async def test_post_json_explains_insufficient_balance() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": {"message": "Insufficient Balance"}})

    with pytest.raises(ProviderError) as info:
        await post_json(
            _client(handler), "http://x", headers={}, payload={}, timeout_s=1, sleep=_no_sleep
        )

    assert info.value.code == "provider_billing"
    assert "no credit" in info.value.message
    assert "Insufficient Balance" in info.value.message


@pytest.mark.anyio
async def test_post_json_reports_unreachable_after_retries() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderError) as info:
        await post_json(
            _client(handler), "http://x", headers={}, payload={}, timeout_s=1, sleep=_no_sleep
        )

    assert info.value.code == "provider_unreachable"
