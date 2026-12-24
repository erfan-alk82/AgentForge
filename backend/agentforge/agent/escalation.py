"""Moving an agent up a model tier when its work fails verification (ADR 0027)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from agentforge.models import ModelTier, ProviderRecord
from agentforge.providers import AssistantTurn, ChatProvider, Message, ProviderError, ToolSpec

# Failed checks on one tier before the work moves to the next: the first one goes back to
# the same model, the second one moves up.
FAILURES_PER_TIER = 2


class Client(ChatProvider, Protocol):
    """A model client that says which provider it is using now (quota.FallbackProvider)."""

    @property
    def record(self) -> ProviderRecord: ...


# The next tier above the given one that has a model not tried yet, with budget left.
FindRung = Callable[[ModelTier, frozenset[str]], Awaitable[tuple[ModelTier, ProviderRecord] | None]]
Connect = Callable[[ProviderRecord], Client]


@dataclass(frozen=True)
class Rung:
    """Who answers for the agent: the tier and its model."""

    agent_name: str
    tier: ModelTier
    provider_name: str
    model: str

    def data(self) -> dict[str, str]:
        return {
            "agent_name": self.agent_name,
            "tier": self.tier,
            "provider_name": self.provider_name,
            "model": self.model,
        }


class TierLadder:
    """A ChatProvider that starts on its tier's model and can move up.

    It only changes which model answers. Tools, permissions, approvals and the
    per-run spend belong to the agent and the run, so they stay as they were.
    """

    def __init__(
        self,
        agent_name: str,
        tier: ModelTier,
        client: Client,
        find: FindRung,
        connect: Connect,
    ) -> None:
        self._agent_name = agent_name
        self._tier = tier
        self._client = client
        self._find = find
        self._connect = connect
        self._tried: set[str] = set()

    @property
    def record(self) -> ProviderRecord:
        """The provider currently answering."""
        return self._client.record

    @property
    def tier(self) -> ModelTier:
        return self._tier

    @property
    def rung(self) -> Rung:
        record = self._client.record
        return Rung(self._agent_name, self._tier, record.name, record.model)

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        return await self._client.chat(messages, tools)

    async def climb(self) -> Rung | None:
        """Move to the next tier's model; None when there is none to move to."""
        self._tried.add(self._client.record.id)
        while True:
            found = await self._find(self._tier, frozenset(self._tried))
            if found is None:
                return None
            tier, record = found
            self._tried.add(record.id)
            try:
                client = self._connect(record)
            except ProviderError:
                continue  # That model can't be used (e.g. its key is gone); look further.
            self._tier, self._client = tier, client
            return self.rung
