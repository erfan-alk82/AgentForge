"""Runs each task on each model, in a throwaway workspace.

Unattended approvals: the agent is given only the file tools, and file changes are
automatic inside the run's temporary workspace. It has no command, GitHub, MCP or
memory tools, and anything else that would ask for approval is refused. This is set
up here only; the approval path of normal tasks is untouched.

A task with a check script runs code the model wrote. That happens in a separate
Python process with a time limit and without the environment's secrets, but it is
not a sandbox, so it needs the caller's explicit yes.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from agentforge.agent.loop import AgentLoop, Decision, StepLimitError
from agentforge.agent.telemetry import Metered, RunTelemetry
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent.workspace import Workspace
from agentforge.budgets import RateLimiter, estimate_tokens
from agentforge.evals.config import Target
from agentforge.evals.tasks import Task
from agentforge.models import Permissions, ProviderRecord
from agentforge.provider_service import ProviderService
from agentforge.providers import (
    AssistantTurn,
    ChatProvider,
    Message,
    ProviderError,
    ToolCall,
    ToolSpec,
    Usage,
)
from agentforge.routing_report import total_cost

FILE_TOOLS = ("list_directory", "read_file", "search_files", "write_file", "edit_file")
PERMISSIONS = Permissions(files="auto", commands="off", github="off")
CHECK_TIMEOUT_S = 30.0
# All a check needs to start Python; keys and tokens in the environment are left out.
CHECK_ENVIRONMENT = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR")

Connect = Callable[[ProviderRecord], ChatProvider]
Status = Literal["passed", "failed", "error"]


class CostLimitReached(Exception):
    """The next model call would pass the evaluation's cost limit."""


@dataclass(frozen=True)
class Outcome:
    task: str
    tier: str
    name: str
    model: str
    # "error": the model could not be reached, which says nothing about its work.
    status: Status
    detail: str
    seconds: float
    input_tokens: int
    output_tokens: int
    # USD; None when it can't be told.
    cost: float | None


class Spend:
    def __init__(self, limit: float | None) -> None:
        self.limit = limit
        self.total = 0.0


class _Client:
    """One model during one run: its request rate, and the evaluation's cost limit."""

    def __init__(
        self, inner: ChatProvider, target: Target, spend: Spend, limiter: RateLimiter
    ) -> None:
        self._inner = inner
        self._target = target
        self._spend = spend
        self._limiter = limiter
        # A paid call that reported no usage: what it cost can't be told.
        self.unmeasured = False

    @property
    def record(self) -> ProviderRecord:
        return self._target.record

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        estimate = Usage(input_tokens=estimate_tokens(messages, tools))
        next_cost = ProviderService.cost(self.record, estimate) or 0.0
        limit = self._spend.limit
        spent = self._spend.total
        if limit is not None and (spent >= limit or spent + next_cost > limit):
            raise CostLimitReached
        if self._target.requests_per_minute:
            await self._limiter.acquire(self.record.id, self._target.requests_per_minute)
        turn = await self._inner.chat(messages, tools)
        usage = turn.usage
        if not (usage.input_tokens or usage.output_tokens) and not self._target.local:
            self.unmeasured = True
            usage = estimate  # still counts toward the limit
        self._spend.total += ProviderService.cost(self.record, usage) or 0.0
        return turn


async def evaluate(
    tasks: Sequence[Task],
    targets: Sequence[Target],
    connect: Connect,
    *,
    spend: Spend,
    repeat: int,
    max_steps: int,
    timeout_s: float,
    done: list[Outcome],
) -> None:
    """Append one outcome per run to `done`, so a stopped evaluation keeps what it has."""
    limiter = RateLimiter()
    for _ in range(repeat):
        for task in tasks:
            for target in targets:
                done.append(
                    await run_one(task, target, connect, spend, limiter, max_steps, timeout_s)
                )


async def run_one(
    task: Task,
    target: Target,
    connect: Connect,
    spend: Spend,
    limiter: RateLimiter,
    max_steps: int,
    timeout_s: float,
) -> Outcome:
    with tempfile.TemporaryDirectory(prefix="agentforge-eval-") as temporary:
        root = Path(temporary) / "workspace"
        _seed(root, task)
        telemetry = RunTelemetry(ProviderService.cost)
        status: Status = "failed"
        detail = ""
        client: _Client | None = None
        started = time.perf_counter()
        try:
            client = _Client(connect(target.record), target, spend, limiter)
            loop = AgentLoop(
                Metered(client, telemetry, lambda: target.tier, worker=True),
                Workspace(root, max_output_chars=20_000, command_timeout_s=CHECK_TIMEOUT_S),
                emit=_ignore,
                request_approval=_refuse,
                max_steps=max_steps,
                tools=tuple(TOOLS_BY_NAME[name] for name in FILE_TOOLS),
                permissions=PERMISSIONS,
            )
            await asyncio.wait_for(loop.run(task.prompt), timeout_s)
        except StepLimitError:
            detail = "reached the step limit"
        except TimeoutError:
            detail = "timed out"
        except ProviderError as exc:
            status, detail = "error", exc.message
        except CostLimitReached:
            raise
        except Exception as exc:  # one broken run must not lose the others
            status, detail = "error", f"{type(exc).__name__}: {exc}"
        seconds = time.perf_counter() - started
        if status != "error" and await asyncio.to_thread(passes, task, root):
            status = "passed"

        records = telemetry.records(
            uuid.uuid4().hex, task.kind, "evaluation", completed=status == "passed"
        )
        unmeasured = client is not None and client.unmeasured
        return Outcome(
            task=task.id,
            tier=target.tier,
            name=target.record.name,
            model=target.record.model,
            status=status,
            detail=detail,
            seconds=seconds,
            input_tokens=sum(r.input_tokens for r in records),
            output_tokens=sum(r.output_tokens for r in records),
            cost=None if unmeasured else total_cost(records),
        )


def _seed(root: Path, task: Task) -> None:
    root.mkdir()
    for name, content in task.files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def passes(task: Task, root: Path) -> bool:
    """Whether the task's own check accepts the workspace."""
    if task.script is None:
        try:
            return task.check is not None and task.check(root)
        except (OSError, UnicodeError):
            return False
    # The last line proves the script got to its end: an early exit is not a pass.
    token = uuid.uuid4().hex
    script = root.parent / "check.py"
    script.write_text(
        f"import sys\nsys.path.append(sys.argv[1])\n{task.script}print('{token}')\n",
        encoding="utf-8",
    )
    environment = {name: os.environ[name] for name in CHECK_ENVIRONMENT if name in os.environ}
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(script), str(root)],
            cwd=root,
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=CHECK_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False
    return result.returncode == 0 and token.encode() in result.stdout


async def _ignore(_kind: str, _data: dict[str, Any]) -> None:
    return None


async def _refuse(_call: ToolCall) -> Decision:
    return Decision(False, "Nobody is here to approve this during an evaluation.")
