"""Model provider adapters behind a provider-neutral interface."""

from __future__ import annotations

import httpx

from agentforge.models import ModelParams, ProviderKind, ProviderRecord
from agentforge.providers.anthropic import AnthropicProvider
from agentforge.providers.base import (
    AssistantTurn,
    ChatProvider,
    Message,
    ProviderError,
    ToolCall,
    ToolSpec,
    Usage,
)
from agentforge.providers.litellm_adapter import LiteLLMProvider
from agentforge.providers.openai_compat import OpenAICompatibleProvider

__all__ = [
    "AssistantTurn",
    "ChatProvider",
    "Message",
    "ProviderError",
    "ToolCall",
    "ToolSpec",
    "Usage",
    "build_provider",
]


def build_provider(
    record: ProviderRecord,
    client: httpx.AsyncClient,
    *,
    timeout_s: float,
    params: ModelParams | None = None,
) -> ChatProvider:
    options = {
        "base_url": record.base_url,
        "model": record.model,
        "api_key": record.api_key,
        "timeout_s": timeout_s,
        "params": params,
    }
    if record.kind is ProviderKind.LITELLM:
        return LiteLLMProvider(**options)  # type: ignore[arg-type]
    if record.kind is ProviderKind.ANTHROPIC:
        return AnthropicProvider(client, **options)  # type: ignore[arg-type]
    return OpenAICompatibleProvider(client, **options)  # type: ignore[arg-type]
