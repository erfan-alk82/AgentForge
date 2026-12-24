"""What each run used on each model tier, and whether it worked there (ADR 0032)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from agentforge.agent.escalation import Client
from agentforge.models import ModelTier, ProviderRecord, RoutingRecord, utcnow
from agentforge.providers import AssistantTurn, Message, ToolSpec, Usage

# USD, or None when the model's prices are unknown.
CostOf = Callable[[ProviderRecord, Usage], float | None]


@dataclass
class _Tally:
    record: ProviderRecord
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = 0.0
    failed_checks: int = 0
    # How the last check on this model went; None when none ran.
    last_check: bool | None = None


class RunTelemetry:
    """Collects one run's use, per tier, model and whether the agent changes things."""

    def __init__(self, cost_of: CostOf) -> None:
        self._cost_of = cost_of
        self._tallies: dict[tuple[ModelTier, str, bool], _Tally] = {}

    def used(self, tier: ModelTier, record: ProviderRecord, worker: bool, usage: Usage) -> None:
        tally = self._tally(tier, record, worker)
        tally.input_tokens += usage.input_tokens
        tally.output_tokens += usage.output_tokens
        cost = self._cost_of(record, usage)
        tally.cost = None if cost is None or tally.cost is None else tally.cost + cost

    def checked(self, tier: ModelTier, record: ProviderRecord, passed: bool) -> None:
        tally = self._tally(tier, record, True)
        tally.failed_checks += not passed
        tally.last_check = passed

    def records(
        self, run_id: str, kind: str, project_id: str, *, completed: bool
    ) -> list[RoutingRecord]:
        now = utcnow()
        records = []
        for (tier, provider_id, worker), tally in self._tallies.items():
            # Work moved off a tier keeps that tier's failed check, so it counts against it.
            passed = completed and tally.last_check is not False
            attempts = tally.failed_checks + (tally.last_check is True)
            records.append(
                RoutingRecord(
                    run_id=run_id,
                    kind=kind,
                    tier=tier,
                    provider_id=provider_id,
                    provider_name=tally.record.name,
                    model=tally.record.model,
                    worker=worker,
                    input_tokens=tally.input_tokens,
                    output_tokens=tally.output_tokens,
                    cost=tally.cost,
                    attempts=max(1, attempts) if worker else 0,
                    passed=passed,
                    checked=tally.last_check is not None,
                    run_completed=completed,
                    created_at=now,
                    project_id=project_id,
                )
            )
        return records

    def _tally(self, tier: ModelTier, record: ProviderRecord, worker: bool) -> _Tally:
        return self._tallies.setdefault((tier, record.id, worker), _Tally(record))


class Metered:
    """A ChatProvider that counts what an agent uses, on whichever model answers."""

    def __init__(
        self,
        client: Client,
        telemetry: RunTelemetry,
        tier: Callable[[], ModelTier],
        worker: bool,
    ) -> None:
        self._client = client
        self._telemetry = telemetry
        self._tier = tier
        self._worker = worker

    @property
    def record(self) -> ProviderRecord:
        """The provider currently answering; choosing a reviewer depends on it (ADR 0033)."""
        return self._client.record

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        turn = await self._client.chat(messages, tools)
        self._telemetry.used(self._tier(), self._client.record, self._worker, turn.usage)
        return turn

    def checked(self, passed: bool) -> None:
        """The project's checks ran on this agent's work."""
        self._telemetry.checked(self._tier(), self._client.record, passed)
