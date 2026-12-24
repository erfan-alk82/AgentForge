"""`python -m agentforge.evals --models models.json` compares models on the task set."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from agentforge.evals.config import ConfigError, Target, load
from agentforge.evals.report import render, summarize
from agentforge.evals.runner import Connect, CostLimitReached, Outcome, Spend, evaluate
from agentforge.evals.tasks import TASKS, Task
from agentforge.models import ProviderRecord
from agentforge.providers import ChatProvider, build_provider
from agentforge.services import create_http_client

DESCRIPTION = """Replay a fixed set of small tasks on the models in a file, and compare
success, cost and time.

Each run gets a new temporary workspace. The agent may read and change files there
without asking and has no other tools: no commands, GitHub, MCP or memory. Your
workspaces, database, memory and Monitoring numbers are not opened."""

EXAMPLE = """models file:
  {"models": [
    {"tier": "local", "name": "ollama", "base_url": "http://localhost:11434/v1",
     "model": "qwen3:8b"},
    {"tier": "mid", "name": "hosted", "base_url": "https://api.example.com/v1",
     "model": "some-model", "api_key_env": "EXAMPLE_API_KEY",
     "input_price": 0.5, "output_price": 1.5, "requests_per_minute": 20}
  ]}
prices are USD per million tokens; without them a cost shows as unknown."""


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _amount(text: str) -> float:
    value = float(text)
    if not value > 0:
        raise argparse.ArgumentTypeError("must be more than 0")
    return value


def parser() -> argparse.ArgumentParser:
    parse = argparse.ArgumentParser(
        prog="python -m agentforge.evals",
        description=DESCRIPTION,
        epilog=EXAMPLE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parse.add_argument("--models", type=Path, required=True, help="the models to compare (JSON)")
    parse.add_argument(
        "--task",
        action="append",
        choices=[task.id for task in TASKS],
        help="run only this task (may be repeated)",
    )
    parse.add_argument("--repeat", type=_positive, default=1, help="runs per task and model")
    parse.add_argument(
        "--allow-remote", action="store_true", help="allow models that are not on this machine"
    )
    parse.add_argument(
        "--run-model-code",
        action="store_true",
        help="also run the tasks whose check executes code the model wrote; this is not a "
        "sandbox, so that code can do what your user account can",
    )
    parse.add_argument(
        "--cost-limit", type=_amount, help="stop before a call would pass this many USD"
    )
    parse.add_argument("--max-steps", type=_positive, default=10, help="model calls per run")
    parse.add_argument("--timeout", type=_amount, default=300.0, help="seconds per run")
    parse.add_argument("--json", type=Path, help="also write the results to this file")
    parse.add_argument("--dry-run", action="store_true", help="only list what would run")
    return parse


def plan(tasks: Sequence[Task], skipped: Sequence[Task], targets: Sequence[Target], n: int) -> str:
    lines = ["Models:"]
    for target in targets:
        record = target.record
        where = "local" if target.local else "REMOTE"
        price = "" if target.priced else ", price unknown"
        lines.append(f"  {target.tier}: {record.name} ({record.model}), {where}{price}")
    lines.append(f"Tasks: {', '.join(t.id for t in tasks) or 'none'}")
    if skipped:
        ids = ", ".join(t.id for t in skipped)
        lines.append(f"Skipped without --run-model-code: {ids}")
    runs = len(tasks) * len(targets) * n
    lines.append(f"Runs: {runs} (tasks {len(tasks)} x models {len(targets)} x repeat {n})")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None, connect: Connect | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        targets = load(args.models, os.environ)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 2
    chosen = [task for task in TASKS if not args.task or task.id in args.task]
    tasks = [t for t in chosen if args.run_model_code or not t.runs_model_code]
    skipped = [t for t in chosen if t not in tasks]
    print(plan(tasks, skipped, targets, args.repeat))
    if args.cost_limit is not None:
        print(f"Cost limit: ${args.cost_limit:g}")
        unpriced = [t.record.name for t in targets if not t.priced]
        if unpriced:
            names = ", ".join(unpriced)
            print(f"A cost limit needs prices. Add them for: {names}.", file=sys.stderr)
            return 2
    if args.dry_run:
        return 0
    remote = [t.record.name for t in targets if not t.local]
    if remote and not args.allow_remote:
        print(
            f"{', '.join(remote)} would send the tasks off this machine and may cost money. "
            "Add --allow-remote to go ahead.",
            file=sys.stderr,
        )
        return 2
    if not tasks:
        print("Nothing to run.", file=sys.stderr)
        return 2
    return asyncio.run(_run(args, tasks, targets, connect))


async def _run(
    args: argparse.Namespace,
    tasks: list[Task],
    targets: list[Target],
    connect: Connect | None,
) -> int:
    spend = Spend(args.cost_limit)
    outcomes: list[Outcome] = []
    stopped = False
    async with create_http_client() as http:

        def real(record: ProviderRecord) -> ChatProvider:
            return build_provider(record, http, timeout_s=args.timeout)

        try:
            await evaluate(
                tasks,
                targets,
                connect or real,
                spend=spend,
                repeat=args.repeat,
                max_steps=args.max_steps,
                timeout_s=args.timeout,
                done=outcomes,
            )
        except CostLimitReached:
            stopped = True
    print()
    if stopped:
        planned = len(tasks) * len(targets) * args.repeat
        print(
            f"Stopped at the cost limit after {len(outcomes)} of {planned} runs, with "
            f"about ${spend.total:.4f} spent including the unfinished run."
        )
    print(render(outcomes))
    if args.json:
        _save(args.json, outcomes, stopped)
    return 3 if stopped else 0


def _save(path: Path, outcomes: list[Outcome], stopped: bool) -> None:
    data = {
        "stopped_at_cost_limit": stopped,
        "summary": summarize(outcomes),
        "runs": [asdict(outcome) for outcome in outcomes],
    }
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
