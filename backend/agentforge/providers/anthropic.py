"""Adapter for the Anthropic Messages API (`POST {base_url}/v1/messages`)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from agentforge.models import ModelParams
from agentforge.providers.base import (
    AssistantTurn,
    Message,
    ProviderError,
    ToolCall,
    ToolSpec,
    Usage,
    post_json,
    usage_from,
)
from agentforge.providers.streaming import StreamChunk, stream_events

ANTHROPIC_VERSION = "2023-06-01"
MAX_OUTPUT_TOKENS = 4096


class AnthropicProvider:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        base_url: str,
        model: str,
        api_key: str | None,
        timeout_s: float,
        params: ModelParams | None = None,
    ) -> None:
        if not api_key:
            raise ProviderError("provider_auth", "Anthropic requires an API key.")
        self._client = client
        self._url = base_url.rstrip("/") + "/v1/messages"
        self._model = model
        self._api_key = api_key
        self._timeout_s = timeout_s
        params = params or ModelParams()
        self._params: dict[str, Any] = {"max_tokens": params.max_output_tokens or MAX_OUTPUT_TOKENS}
        if params.temperature is not None:
            # The Messages API accepts 0 to 1. Reasoning effort has no equivalent here.
            self._params["temperature"] = min(params.temperature, 1.0)

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        payload: dict[str, Any] = {
            "model": self._model,
            **self._params,
            "messages": _to_wire(messages),
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]
        headers = {"x-api-key": self._api_key, "anthropic-version": ANTHROPIC_VERSION}
        body = await post_json(
            self._client, self._url, headers=headers, payload=payload, timeout_s=self._timeout_s
        )
        return _parse_turn(body)

    async def stream(self, messages: list[Message]) -> AsyncIterator[StreamChunk]:
        """Text-only streaming reply (Messages API events)."""
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        payload: dict[str, Any] = {
            "model": self._model,
            **self._params,
            "messages": _to_wire(messages),
            "stream": True,
        }
        if system:
            payload["system"] = system
        headers = {"x-api-key": self._api_key, "anthropic-version": ANTHROPIC_VERSION}
        input_tokens = 0
        events = stream_events(
            self._client, self._url, headers=headers, payload=payload, timeout_s=self._timeout_s
        )
        async for event in events:
            kind = event.get("type")
            if kind == "message_start":
                usage = (event.get("message") or {}).get("usage") or {}
                input_tokens = int(usage.get("input_tokens") or 0)
            elif kind == "content_block_delta":
                delta = event.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    yield StreamChunk(text=str(delta["text"]))
            elif kind == "message_delta":
                output = int((event.get("usage") or {}).get("output_tokens") or 0)
                yield StreamChunk(usage=Usage(input_tokens, output))
            elif kind == "error":
                detail = (event.get("error") or {}).get("message", "stream error")
                raise ProviderError("provider_http_error", f"Provider error: {detail}")


def _to_wire(messages: list[Message]) -> list[dict[str, Any]]:
    """Convert to Anthropic turns; consecutive tool results share one user turn."""
    wire: list[dict[str, Any]] = []
    for message in messages:
        if message.role == "system":
            continue
        if message.role == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": message.tool_call_id,
                "content": message.content,
            }
            previous = wire[-1] if wire else None
            if previous and previous["role"] == "user" and _is_tool_results(previous):
                previous["content"].append(block)
            else:
                wire.append({"role": "user", "content": [block]})
            continue
        if message.role == "assistant":
            content: list[dict[str, Any]] = []
            if message.content:
                content.append({"type": "text", "text": message.content})
            content.extend(
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                for c in message.tool_calls
            )
            wire.append({"role": "assistant", "content": content})
            continue
        wire.append({"role": "user", "content": message.content})
    return wire


def _is_tool_results(turn: dict[str, Any]) -> bool:
    content = turn["content"]
    return isinstance(content, list) and all(b.get("type") == "tool_result" for b in content)


def _parse_turn(body: dict[str, Any]) -> AssistantTurn:
    blocks = body.get("content")
    if not isinstance(blocks, list):
        raise ProviderError("provider_bad_response", "Provider response had no content.")
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    calls = tuple(
        ToolCall(id=b["id"], name=b["name"], arguments=b.get("input") or {})
        for b in blocks
        if b.get("type") == "tool_use"
    )
    usage = usage_from(body, "input_tokens", "output_tokens")
    return AssistantTurn(text=text, tool_calls=calls, usage=usage)
