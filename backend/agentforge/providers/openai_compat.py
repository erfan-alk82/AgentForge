"""Adapter for OpenAI-compatible chat completion APIs.

Covers OpenAI, OpenRouter, Groq, Together, Ollama (`/v1`), LM Studio, vLLM and
any other server that implements `POST {base_url}/chat/completions`.
"""

from __future__ import annotations

import json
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
    post_json,
    usage_from,
)
from agentforge.providers.streaming import StreamChunk, stream_events


class OpenAICompatibleProvider:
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
        self._client = client
        self._params = _wire_params(params or ModelParams(), base_url)
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._api_key = api_key
        self._timeout_s = timeout_s

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [_to_wire(message) for message in messages],
            **self._params,
        }
        if tools:
            payload["tools"] = [_tool_to_wire(tool) for tool in tools]
            payload["tool_choice"] = "auto"
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        body = await post_json(
            self._client, self._url, headers=headers, payload=payload, timeout_s=self._timeout_s
        )
        return _parse_turn(body)

    async def stream(self, messages: list[Message]) -> AsyncIterator[StreamChunk]:
        """Text-only streaming reply; usage arrives in the last chunk when supported."""
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [_to_wire(message) for message in messages],
            "stream": True,
            "stream_options": {"include_usage": True},
            **self._params,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        started = False
        try:
            async for chunk in self._stream(payload, headers):
                started = True
                yield chunk
        except ProviderError as exc:
            # Some servers reject stream_options; retry once without it.
            if started or "HTTP 400" not in exc.message:
                raise
            payload.pop("stream_options")
            async for chunk in self._stream(payload, headers):
                yield chunk

    async def _stream(
        self, payload: dict[str, Any], headers: dict[str, str]
    ) -> AsyncIterator[StreamChunk]:
        events = stream_events(
            self._client, self._url, headers=headers, payload=payload, timeout_s=self._timeout_s
        )
        async for event in events:
            for chunk in stream_chunks(event):
                yield chunk


def _wire_params(params: ModelParams, base_url: str) -> dict[str, Any]:
    wire: dict[str, Any] = {}
    if params.temperature is not None:
        wire["temperature"] = params.temperature
    if params.max_output_tokens is not None:
        # OpenAI renamed the field; most compatible servers only know the old name.
        official = httpx.URL(base_url).host == "api.openai.com"
        wire["max_completion_tokens" if official else "max_tokens"] = params.max_output_tokens
    if params.reasoning_effort is not None:
        wire["reasoning_effort"] = params.reasoning_effort
    return wire


def stream_chunks(event: dict[str, Any]) -> list[StreamChunk]:
    """Text and usage from one OpenAI-format streaming chunk (shared with LiteLLM)."""
    chunks: list[StreamChunk] = []
    choices = event.get("choices") or []
    first = choices[0] if choices and isinstance(choices[0], dict) else {}
    delta = first.get("delta")
    text = delta.get("content") if isinstance(delta, dict) else None
    if isinstance(text, str) and text:
        chunks.append(StreamChunk(text=text))
    if isinstance(event.get("usage"), dict):
        chunks.append(StreamChunk(usage=usage_from(event, "prompt_tokens", "completion_tokens")))
    return chunks


def _tool_to_wire(tool: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def _to_wire(message: Message) -> dict[str, Any]:
    if message.role == "tool":
        return {"role": "tool", "tool_call_id": message.tool_call_id, "content": message.content}
    wire: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        wire["content"] = message.content or None
        wire["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in message.tool_calls
        ]
    return wire


def _parse_turn(body: dict[str, Any]) -> AssistantTurn:
    try:
        message = body["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError("provider_bad_response", "Provider response had no message.") from exc
    calls = tuple(
        ToolCall(
            id=raw.get("id") or f"call_{index}",
            name=raw["function"]["name"],
            arguments=_parse_arguments(raw["function"].get("arguments")),
        )
        for index, raw in enumerate(message.get("tool_calls") or [])
    )
    usage = usage_from(body, "prompt_tokens", "completion_tokens")
    return AssistantTurn(text=message.get("content") or "", tool_calls=calls, usage=usage)


def _parse_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {"_invalid_json": str(raw)}
    return parsed if isinstance(parsed, dict) else {"_invalid_json": str(raw)}
