"""Success and cost per model tier, and what they suggest (ADR 0032)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentforge.agent.telemetry import Metered, RunTelemetry
from agentforge.identity import ProjectScope, current_scope
from agentforge.models import RoutingRecord, utcnow
from agentforge.routing_report import report
from agentforge.storage import SqliteStorage


def _record(run: str, tier: str = "economy", passed: bool = True, **extra: object) -> RoutingRecord:
    values: dict[str, object] = {
        "run_id": run,
        "kind": "single_file",
        "tier": tier,
        "provider_id": tier,
        "provider_name": tier,
        "model": f"{tier}-model",
        "worker": True,
        "cost": 0.1,
        "attempts": 1,
        "passed": passed,
        "checked": True,
        "run_completed": passed,
        "created_at": utcnow(),
    }
    return RoutingRecord.model_validate({**values, **extra})


def test_cost_per_completed_task_includes_what_failed_and_who_only_reviewed() -> None:
    records = [
        _record("a"),
        _record("b", passed=False, attempts=3),
        _record("a", tier="strong", worker=False, attempts=0, cost=0.3),
    ]

    result = report(records, suggest=True)

    assert result["totals"]["completed"] == 1
    assert result["totals"]["cost_per_completed"] == pytest.approx(0.5)
    [row] = result["rows"]
    assert (row["tier"], row["passed"], row["tasks"], row["attempts"]) == ("economy", 1, 2, 4)
    assert row["cost_per_completed"] == pytest.approx(0.2)
    assert result["suggestions"] == []  # two tasks are too few to judge


def test_an_unknown_price_is_not_counted_as_free() -> None:
    result = report([_record("a"), _record("b", cost=None)], suggest=False)

    assert result["totals"]["cost"] is None
    assert result["rows"][0]["cost_per_completed"] is None


def test_a_tier_that_mostly_fails_is_suggested_up_and_only_to_the_owner() -> None:
    records = [_record(str(n), passed=n == 0) for n in range(5)]

    [advice] = report(records, suggest=True)["suggestions"]

    assert (advice["current"], advice["suggested"]) == ("economy", "mid")
    assert "1 of 5" in advice["reason"]
    assert report(records, suggest=False)["suggestions"] == []


def test_a_cheaper_tier_that_keeps_passing_is_suggested() -> None:
    records = [_record(str(n), tier="local") for n in range(5)]

    [advice] = report(records, suggest=True)["suggestions"]

    assert (advice["current"], advice["suggested"]) == ("economy", "local")


@pytest.mark.anyio
async def test_records_are_kept_and_read_within_their_project(tmp_path: Path) -> None:
    storage = SqliteStorage(tmp_path / "telemetry.db")
    try:
        await storage.add_routing_records(
            [_record("mine", project_id="p"), _record("theirs", project_id="other", cost=None)]
        )
        token = current_scope.set(ProjectScope("p", "owner"))
        try:
            [kept] = await storage.list_routing_records()
        finally:
            current_scope.reset(token)
        assert (kept.run_id, kept.worker, kept.cost) == ("mine", True, 0.1)
        assert len(await storage.list_routing_records()) == 2
    finally:
        storage.close()


def test_metering_an_agent_still_says_which_model_answers() -> None:
    """Choosing an independent reviewer looks at the model in use, not the one it began with."""

    class Answering:
        record = "first"

        async def chat(self, messages: object, tools: object) -> None: ...

    client = Answering()
    telemetry = RunTelemetry(lambda *_: None)
    metered = Metered(client, telemetry, lambda: "default", True)  # type: ignore[arg-type]
    client.record = "after a fallback"

    assert metered.record == "after a fallback"
