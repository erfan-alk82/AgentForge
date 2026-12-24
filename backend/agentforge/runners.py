"""Device runners (#72, ADR 0019): another computer runs the workspace tools of a task.

The server keeps the models, keys, permissions, approvals and history. A runner only gets
tool calls for tasks its own user started, and runs them inside the folder it was given.
The registry lives in memory: a restarted server forgets its runners and they register again.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from agentforge.agent.tool_base import Tool
from agentforge.agent.tools import CORE_TOOLS
from agentforge.agent.workspace import Workspace, WorkspaceError
from agentforge.errors import AppError, NotFoundError

POLL_S = 25.0
# A runner that asked for work this recently is online; one busy with a job also is.
ONLINE_S = 60.0
MAX_OUTPUT_CHARS = 1_000_000
MAX_RUNNERS_PER_USER = 5
REMOTE_TOOL_NAMES = frozenset(tool.name for tool in CORE_TOOLS)


@dataclass
class Runner:
    id: str
    user_id: str
    project_id: str
    name: str
    system: str
    token_hash: str
    last_seen: float
    queue: asyncio.Queue[dict[str, Any]] = field(default_factory=asyncio.Queue)
    jobs: dict[str, asyncio.Future[dict[str, Any]]] = field(default_factory=dict)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


class RunnerHub:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._runners: dict[str, Runner] = {}

    def register(self, user_id: str, project_id: str, name: str, system: str) -> tuple[Runner, str]:
        # A device that restarts takes its old name back.
        for runner in list(self._runners.values()):
            if (runner.user_id, runner.project_id, runner.name) == (user_id, project_id, name):
                self.remove(runner.id)
        if sum(r.user_id == user_id for r in self._runners.values()) >= MAX_RUNNERS_PER_USER:
            raise AppError("too_many_runners", "Remove one of your runners first.")
        token = secrets.token_urlsafe(32)
        runner = Runner(
            uuid.uuid4().hex, user_id, project_id, name, system, _hash(token), self._clock()
        )
        self._runners[runner.id] = runner
        return runner, token

    def authenticate(self, token: str) -> Runner:
        hashed = _hash(token)
        for runner in self._runners.values():
            if token and secrets.compare_digest(runner.token_hash, hashed):
                return runner
        raise AppError("runner_unknown", "Register the runner again.", status_code=401)

    def list(self, project_id: str) -> list[Runner]:
        return [r for r in self._runners.values() if r.project_id == project_id]

    def get(self, runner_id: str) -> Runner:
        runner = self._runners.get(runner_id)
        if runner is None:
            raise NotFoundError("runner_not_found", "Runner not found.")
        return runner

    def online(self, runner: Runner) -> bool:
        return bool(runner.jobs) or self._clock() - runner.last_seen < ONLINE_S

    def owner(self, runner_id: str) -> str | None:
        runner = self._runners.get(runner_id)
        return runner.user_id if runner else None

    def require_mine(self, runner_id: str, user_id: str, project_id: str) -> Runner:
        """A runner a task may use: the caller's own, in this project, and reachable."""
        runner = self.get(runner_id)
        if runner.project_id != project_id:
            raise NotFoundError("runner_not_found", "Runner not found.")
        if runner.user_id != user_id:
            raise AppError(
                "runner_not_yours", "Only the runner's owner can use it.", status_code=403
            )
        if not self.online(runner):
            raise AppError("runner_offline", "The runner isn't connected.", status_code=409)
        return runner

    def remove(self, runner_id: str) -> None:
        runner = self._runners.pop(runner_id, None)
        if runner is None:
            return
        for future in runner.jobs.values():
            if not future.done():
                future.set_result({"ok": False, "output": "The runner disconnected."})

    async def next_job(self, runner: Runner, wait_s: float = POLL_S) -> dict[str, Any] | None:
        runner.last_seen = self._clock()
        try:
            while True:
                job = await asyncio.wait_for(runner.queue.get(), timeout=wait_s)
                if job["id"] in runner.jobs:  # not one given up on meanwhile
                    return job
        except TimeoutError:
            return None
        finally:
            runner.last_seen = self._clock()

    def finish(self, runner: Runner, job_id: str, ok: bool, output: str | None) -> None:
        runner.last_seen = self._clock()
        future = runner.jobs.get(job_id)
        if future is None or future.done():
            raise NotFoundError("job_not_found", "That job is no longer wanted.")
        future.set_result({"ok": ok, "output": output})

    async def call(
        self, runner_id: str, kind: str, tool: str, arguments: dict[str, Any], timeout_s: float
    ) -> str | None:
        """Run one tool on the device and wait for its answer."""
        runner = self._runners.get(runner_id)
        if runner is None:
            raise WorkspaceError("The device runner is no longer connected.")
        job_id = uuid.uuid4().hex
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        runner.jobs[job_id] = future
        runner.queue.put_nowait({"id": job_id, "kind": kind, "tool": tool, "arguments": arguments})
        try:
            result = await asyncio.wait_for(future, timeout=timeout_s)
        except TimeoutError as exc:
            raise WorkspaceError("The device runner did not answer in time.") from exc
        finally:
            runner.jobs.pop(job_id, None)
        if not result["ok"]:
            raise WorkspaceError(result["output"] or "The device could not do that.")
        return result["output"]


def remote_tool(tool: Tool, hub: RunnerHub, runner_id: str, timeout_s: float) -> Tool:
    """The same tool, carried out on the runner's device instead of on the server."""

    async def handler(_workspace: Workspace, arguments: dict[str, Any]) -> str:
        return await hub.call(runner_id, "call", tool.name, arguments, timeout_s) or ""

    async def preview(_workspace: Workspace, arguments: dict[str, Any]) -> str | None:
        return await hub.call(runner_id, "preview", tool.name, arguments, timeout_s)

    return replace(tool, handler=handler, preview=preview if tool.preview else None, remote=True)
