"""The comparison of tiers and models, as text and as data."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from agentforge.evals.runner import Outcome
from agentforge.routing_report import cost_per, total_cost


def summarize(outcomes: Sequence[Outcome]) -> list[dict[str, Any]]:
    """One row per tier and model, in the order they first ran."""
    groups: dict[tuple[str, str, str], list[Outcome]] = {}
    for outcome in outcomes:
        groups.setdefault((outcome.tier, outcome.name, outcome.model), []).append(outcome)
    rows = []
    for (tier, name, model), runs in groups.items():
        judged = [o for o in runs if o.status != "error"]
        passed = sum(o.status == "passed" for o in judged)
        cost = total_cost(runs)
        rows.append(
            {
                "tier": tier,
                "name": name,
                "model": model,
                "passed": passed,
                "runs": len(judged),
                "errors": len(runs) - len(judged),
                "success_rate": passed / len(judged) if judged else None,
                "tokens": sum(o.input_tokens + o.output_tokens for o in runs),
                "cost": cost,
                "cost_per_passed": cost_per(cost, passed),
                "seconds": sum(o.seconds for o in runs) / len(runs),
            }
        )
    return rows


def render(outcomes: Sequence[Outcome]) -> str:
    """Plain ASCII, so it prints on any console."""
    if not outcomes:
        return "No runs finished."
    header = ["tier", "model", "passed", "errors", "tokens", "cost", "cost/passed", "avg time"]
    rows = [
        [
            row["tier"],
            f"{row['name']} ({row['model']})",
            _rate(row["passed"], row["runs"]),
            str(row["errors"]),
            str(row["tokens"]),
            _money(row["cost"]),
            _money(row["cost_per_passed"]) if row["passed"] else "-",
            f"{row['seconds']:.1f}s",
        ]
        for row in summarize(outcomes)
    ]
    lines = [_table(header, rows), "", "By task (passed/runs):"]
    names = list(dict.fromkeys(o.name for o in outcomes))
    by_task = []
    for task in dict.fromkeys(o.task for o in outcomes):
        cells = [task]
        for name in names:
            judged = [
                o for o in outcomes if (o.task, o.name) == (task, name) and o.status != "error"
            ]
            passed = sum(o.status == "passed" for o in judged)
            cells.append(f"{passed}/{len(judged)}")
        by_task.append(cells)
    lines.append(_table(["task", *names], by_task))
    problems = dict.fromkeys(f"{o.name}: {o.detail}" for o in outcomes if o.status == "error")
    if problems:
        lines += ["", "Errors:", *problems]
    return "\n".join(lines)


def _rate(passed: int, runs: int) -> str:
    return f"{passed}/{runs} ({passed / runs:.0%})" if runs else "0/0"


def _money(value: float | None) -> str:
    return "unknown" if value is None else f"${value:.4f}"


def _table(header: list[str], rows: list[list[str]]) -> str:
    widths = [max(len(row[i]) for row in [header, *rows]) for i in range(len(header))]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in [header, *rows]
    )
