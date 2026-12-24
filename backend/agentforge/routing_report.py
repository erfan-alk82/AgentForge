"""Which tier succeeded for which kind of task, at what cost (ADR 0032)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any, Protocol

from agentforge.models import RoutingRecord
from agentforge.routing import KIND_TIERS
from agentforge.tiers import REQUIREMENTS

# A suggestion needs this many checked tasks on a tier.
MIN_TASKS = 5
GOOD_RATE = 0.8
POOR_RATE = 0.5


class Costed(Protocol):
    """Anything with a cost in USD, or None when it is unknown."""

    @property
    def cost(self) -> float | None: ...


def report(records: list[RoutingRecord], *, suggest: bool) -> dict[str, Any]:
    """Totals, one row per kind and tier, and (for the owner) better default tiers."""
    workers = [r for r in records if r.worker]
    groups: dict[tuple[str, str], list[RoutingRecord]] = defaultdict(list)
    for record in workers:
        groups[record.kind, record.tier].append(record)
    completed = len({r.run_id for r in records if r.run_completed})
    total = total_cost(records)
    return {
        "totals": {
            "tasks": len({r.run_id for r in records}),
            "completed": completed,
            "cost": total,
            "cost_per_completed": cost_per(total, completed),
        },
        "rows": [_row(kind, tier, groups[kind, tier]) for kind, tier in sorted(groups, key=_order)],
        "suggestions": suggestions(workers) if suggest else [],
    }


def suggestions(records: list[RoutingRecord]) -> list[dict[str, str]]:
    """Default tiers the history argues against. Advice only: nothing applies it."""
    # kind -> tier -> run -> whether every checked model of that run on the tier passed
    seen: dict[str, dict[str, dict[str, bool]]] = defaultdict(lambda: defaultdict(dict))
    for record in records:
        if record.checked:
            runs = seen[record.kind][record.tier]
            runs[record.run_id] = record.passed and runs.get(record.run_id, True)
    ladder: list[str] = list(REQUIREMENTS)
    found = []
    for kind, current in KIND_TIERS.items():
        if current not in ladder:
            continue
        tiers = {t: (sum(runs.values()), len(runs)) for t, runs in seen.get(kind, {}).items()}
        enough = {t: (p, n) for t, (p, n) in tiers.items() if n >= MIN_TASKS}
        good = [t for t in ladder if t in enough and enough[t][0] >= GOOD_RATE * enough[t][1]]
        at = ladder.index(current)
        cheaper = [t for t in good if ladder.index(t) < at]
        higher = [t for t in good if ladder.index(t) > at]
        if cheaper:
            tier, why = cheaper[0], _passed(cheaper[0], enough[cheaper[0]])
        elif current in enough and enough[current][0] < POOR_RATE * enough[current][1]:
            if not higher and at + 1 == len(ladder):
                continue
            tier = higher[0] if higher else ladder[at + 1]
            why = _passed(current, enough[current])
        else:
            continue
        found.append({"kind": kind, "current": current, "suggested": tier, "reason": why})
    return found


def _row(kind: str, tier: str, records: list[RoutingRecord]) -> dict[str, Any]:
    runs: dict[str, bool] = {}
    for record in records:
        runs[record.run_id] = record.passed and runs.get(record.run_id, True)
    passed = sum(runs.values())
    cost = total_cost(records)
    return {
        "kind": kind,
        "tier": tier,
        "models": sorted({r.model for r in records}),
        "tasks": len(runs),
        "passed": passed,
        "checked": len({r.run_id for r in records if r.checked}),
        "attempts": sum(r.attempts for r in records),
        "input_tokens": sum(r.input_tokens for r in records),
        "output_tokens": sum(r.output_tokens for r in records),
        "cost": cost,
        "cost_per_completed": cost_per(cost, passed),
    }


def _order(key: tuple[str, str]) -> tuple[str, int]:
    kind, tier = key
    ladder: list[str] = ["default", *REQUIREMENTS]
    return kind, ladder.index(tier)


def total_cost(records: Iterable[Costed]) -> float | None:
    """The sum, or None when any part of it is unknown."""
    costs = [r.cost for r in records]
    return None if any(c is None for c in costs) else sum(c for c in costs if c is not None)


def cost_per(cost: float | None, count: int) -> float | None:
    return None if cost is None or not count else cost / count


def _passed(tier: str, result: tuple[int, int]) -> str:
    return f"The {tier} tier passed {result[0]} of {result[1]} checked tasks of this kind."
