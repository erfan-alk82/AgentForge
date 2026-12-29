"""The conversation of one agent's turn, saved after each step so it can continue
(ADR 0050). Messages are the provider-neutral ones, so another model can take over."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING, Any

from agentforge.providers import Message, ToolCall

if TYPE_CHECKING:
    from agentforge.storage_contract import StorageBackend

# Older tool output is cut first when a saved turn would grow past this.
MAX_SAVED_CHARS = 2_000_000
KEPT_OUTPUT_CHARS = 200
UNKNOWN_OUTCOME = (
    "Unknown: the task stopped while this call ran, so it may or may not have happened. "
    "Check before doing it again."
)
CONTINUING = "The task stopped here and is continuing."


def call_key(call: ToolCall) -> str:
    return json.dumps([call.name, call.arguments], sort_keys=True)


@dataclass(frozen=True)
class SavedTurn:
    messages: list[Message]  # without the system prompt, which is built again
    changed: bool  # something that needs approval ran since the checks last passed
    # Calls that may already have happened: the same call again always asks.
    unconfirmed: frozenset[str]


class TurnMemory:
    def __init__(
        self, storage: StorageBackend, run_id: str, node: str, title: str, note: str = ""
    ) -> None:
        self._storage = storage
        self._run_id = run_id
        self._node = node
        self._title = title
        self.note = note

    async def load(self) -> SavedTurn | None:
        data = await self._storage.get_turn(self._run_id, self._node)
        if data is None or data.get("title") != self._title:
            return None
        messages = [_message(raw) for raw in data.get("messages", [])]
        unconfirmed = set(data.get("unconfirmed", []))
        unconfirmed |= _close_open_calls(messages)
        return SavedTurn(messages, bool(data.get("changed")), frozenset(unconfirmed))

    async def save(
        self, messages: list[Message], changed: bool, unconfirmed: frozenset[str]
    ) -> None:
        data = {
            "title": self._title,
            "changed": changed,
            "unconfirmed": sorted(unconfirmed),
            "messages": [asdict(m) for m in _bounded(messages)],
        }
        await self._storage.save_turn(self._run_id, self._node, data)

    async def clear(self) -> None:
        await self._storage.drop_turn(self._run_id, self._node)


def _message(raw: dict[str, Any]) -> Message:
    calls = tuple(ToolCall(**call) for call in raw.get("tool_calls", []))
    return Message(raw["role"], raw.get("content", ""), calls, raw.get("tool_call_id"))


def _close_open_calls(messages: list[Message]) -> set[str]:
    """Answer calls that have no stored result, and return them."""
    last = next((i for i in reversed(range(len(messages))) if messages[i].tool_calls), None)
    if last is None:
        return set()
    answered = {m.tool_call_id for m in messages[last + 1 :] if m.role == "tool"}
    open_calls = [c for c in messages[last].tool_calls if c.id not in answered]
    end = last + 1 + len(answered)
    messages[end:end] = [Message("tool", UNKNOWN_OUTCOME, tool_call_id=c.id) for c in open_calls]
    return {call_key(c) for c in open_calls}


def _bounded(messages: list[Message]) -> list[Message]:
    kept = list(messages)
    size = sum(len(m.content) for m in kept)
    for index, message in enumerate(kept):
        if size <= MAX_SAVED_CHARS:
            break
        if message.role == "tool" and len(message.content) > KEPT_OUTPUT_CHARS:
            cut = message.content[:KEPT_OUTPUT_CHARS] + " […cut from the saved copy]"
            size -= len(message.content) - len(cut)
            kept[index] = replace(message, content=cut)
    return kept
