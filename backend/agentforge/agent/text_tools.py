"""Recover tool calls that a model wrote as text instead of using function calling.

Small local models (e.g. qwen2.5-coder:3b on Ollama) often reply with
`{"name": "write_file", "arguments": {...}}` in the message body. Treating that
as a final answer silently skips the work, so the loop converts such objects
into real tool calls. Only names of tools the agent is allowed to use count.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import Any

from agentforge.providers import ToolCall

MAX_TEXT_CALLS = 5


def iter_json_objects(text: str) -> list[dict[str, Any]]:
    """All top-level JSON objects in `text`, in order (nested objects are skipped)."""
    decoder = json.JSONDecoder()
    found: list[dict[str, Any]] = []
    position = 0
    while (start := text.find("{", position)) != -1:
        try:
            value, end = decoder.raw_decode(text, start)
        except ValueError:
            position = start + 1
            continue
        if isinstance(value, dict):
            found.append(value)
        position = end
    return found


def parse_text_tool_calls(text: str, allowed: Collection[str], step: int) -> tuple[ToolCall, ...]:
    calls: list[ToolCall] = []
    for obj in iter_json_objects(text):
        name = obj.get("name") or obj.get("tool")
        arguments = obj.get("arguments", obj.get("parameters", {}))
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                continue
        if isinstance(name, str) and name in allowed and isinstance(arguments, dict):
            calls.append(ToolCall(f"text_{step}_{len(calls)}", name, arguments))
        if len(calls) >= MAX_TEXT_CALLS:
            break
    return tuple(calls)


def looks_like_tool_call(text: str) -> bool:
    """A reply that tries to call a tool we could not use (unknown name, bad JSON)."""
    return any(
        "name" in obj and ("arguments" in obj or "parameters" in obj)
        for obj in iter_json_objects(text)
    )
