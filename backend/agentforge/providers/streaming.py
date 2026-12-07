"""Streaming replies (Server-Sent Events) from model providers, for chat.

Agents do not stream: they need whole turns with tool calls. Chat only needs
text, so adapters expose `stream(messages)` yielding text pieces and, at the
end, the token usage when the provider reports it.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx

from agentforge.providers.base import ProviderError, Usage, _http_error


@dataclass(frozen=True)
class StreamChunk:
    text: str = ""
    usage: Usage | None = None


async def stream_events(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_s: float,
) -> AsyncIterator[dict[str, Any]]:
    """POST and yield each JSON `data:` event until the stream ends or says [DONE]."""
    try:
        async with client.stream(
            "POST", url, headers=headers, json=payload, timeout=timeout_s
        ) as response:
            if response.status_code >= 400:
                await response.aread()
                raise _http_error(response)
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    yield event
    except httpx.TimeoutException as exc:
        raise ProviderError("provider_timeout", "The provider timed out.") from exc
    except httpx.HTTPError as exc:
        raise ProviderError(
            "provider_unreachable",
            f"Could not reach the provider ({type(exc).__name__}). Check the base URL.",
        ) from exc
