"""Applying an agent's context limit to the messages sent to a model.

Token counts are estimated (about four characters per token): good enough to keep a
conversation inside a window, and it needs no tokenizer dependency.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

from agentforge.models import ModelParams
from agentforge.providers.base import AssistantTurn, ChatProvider, Message, ProviderError, ToolSpec

CHARS_PER_TOKEN = 4
TRIMMED_TOOL_OUTPUT_CHARS = 400
TRIM_NOTE = "\n… [older tool output shortened to fit the context limit]"


def estimate_tokens(messages: list[Message], tools: list[ToolSpec]) -> int:
    chars = 0
    for message in messages:
        chars += len(message.content)
        for call in message.tool_calls:
            chars += len(call.name) + len(json.dumps(call.arguments))
    for tool in tools:
        chars += len(tool.name) + len(tool.description) + len(json.dumps(tool.parameters))
    return chars // CHARS_PER_TOKEN


def fit(messages: list[Message], tools: list[ToolSpec], params: ModelParams) -> list[Message]:
    """The messages to send under `params.context_limit`. The input is not changed.

    System messages, the first user message (the task) and the latest exchange are
    always kept. An assistant message and the results of its tool calls are dropped
    together, because providers reject a tool result without its call.
    """
    limit = params.context_limit
    if limit is None or estimate_tokens(messages, tools) <= limit:
        return messages
    if params.truncation == "error":
        raise too_long(messages, tools, limit)

    head, groups = split_exchanges(messages)
    if params.truncation == "trim_tool_output":
        for group in groups[:-1]:
            group[:] = [_trim(m) for m in group]
            if estimate_tokens(_join(head, groups), tools) <= limit:
                return _join(head, groups)
    while len(groups) > 1 and estimate_tokens(_join(head, groups), tools) > limit:
        groups.pop(0)
    fitted = _join(head, groups)
    if estimate_tokens(fitted, tools) > limit:
        raise too_long(fitted, tools, limit)
    return fitted


def split_exchanges(messages: list[Message]) -> tuple[list[Message], list[list[Message]]]:
    """The system messages and task, then the history: each reply with its tool results."""
    head: list[Message] = []
    groups: list[list[Message]] = []
    for message in messages:
        if message.role == "system" or (
            message.role == "user" and not groups and not any(m.role == "user" for m in head)
        ):
            head.append(message)
        elif message.role == "tool" and groups:
            groups[-1].append(message)
        else:
            groups.append([message])
    return head, groups


def _join(head: list[Message], groups: list[list[Message]]) -> list[Message]:
    return [*head, *(message for group in groups for message in group)]


def _trim(message: Message) -> Message:
    if message.role != "tool" or len(message.content) <= TRIMMED_TOOL_OUTPUT_CHARS:
        return message
    return replace(message, content=message.content[:TRIMMED_TOOL_OUTPUT_CHARS] + TRIM_NOTE)


def too_long(messages: list[Message], tools: list[ToolSpec], limit: int) -> ProviderError:
    return ProviderError(
        "provider_context",
        f"The conversation needs about {estimate_tokens(messages, tools):,} tokens, more than "
        f"this agent's context limit of {limit:,}. Raise the limit or shorten the task.",
    )


class ContextLimitedProvider:
    """A ChatProvider that fits every request into the agent's context limit."""

    def __init__(self, inner: ChatProvider, params: ModelParams) -> None:
        self._inner = inner
        self._params = params

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        return await self._inner.chat(fit(messages, tools, self._params), tools)

    async def stream(self, messages: list[Message]) -> AsyncIterator[Any]:
        stream = self._inner.stream(fit(messages, [], self._params))  # type: ignore[attr-defined]
        async for chunk in stream:
            yield chunk
