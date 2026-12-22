"""Server-Sent Events stream of a run's events: replay, then follow live."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from agentforge.agent.run_manager import TERMINAL_EVENTS, RunManager
from agentforge.models import RunEvent
from agentforge.storage_contract import StorageBackend

KEEPALIVE_S = 15.0
PROJECT_POLL_S = 1.0
# The browser reconnects by itself, which checks the sign-in again.
PROJECT_STREAM_S = 300.0
# What teammates see of a task when the project doesn't share transcripts: its state, plan
# and approvals, not the model's messages or what the tools read and wrote.
SHARED_EVENT_PREFIXES = (
    "run.",
    "plan.",
    "review.",
    "approval.",
    "agent.",
    "step.",
    "model.",
    "provider.",
)


def shared_event(event_type: str) -> bool:
    return event_type.startswith(SHARED_EVENT_PREFIXES)


def format_sse(event: RunEvent) -> str:
    payload = {
        "seq": event.seq,
        "type": event.type,
        "data": event.data,
        "created_at": event.created_at.isoformat(),
    }
    return f"id: {event.seq}\nevent: run\ndata: {json.dumps(payload)}\n\n"


async def stream_run_events(
    runs: RunManager,
    storage: StorageBackend,
    run_id: str,
    after_seq: int,
    *,
    full: bool = True,
) -> AsyncIterator[str]:
    # Subscribe before replaying so no event falls between the two.
    queue = runs.bus.subscribe(run_id)
    try:
        last_seq = after_seq
        # Replay everything: a resumed run goes on after its earlier `run.failed`.
        for event in await storage.list_events(run_id, after_seq):
            if full or shared_event(event.type):
                yield format_sse(event)
            last_seq = event.seq
        run = await storage.get_run(run_id)
        if run is None or run.status.is_terminal:
            return
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_S)
            except TimeoutError:
                yield ": keepalive\n\n"
                continue
            if event.seq <= last_seq:
                continue
            if full or shared_event(event.type):
                yield format_sse(event)
            last_seq = event.seq
            if event.type in TERMINAL_EVENTS:
                return
    finally:
        runs.bus.unsubscribe(run_id, queue)


async def stream_project_events(
    storage: StorageBackend,
    project_id: str,
    after_seq: int | None,
    *,
    lasts_s: float = PROJECT_STREAM_S,
) -> AsyncIterator[str]:
    """Changes in one project, in order. Reading the database also covers other processes."""
    loop = asyncio.get_running_loop()
    seq = await storage.last_project_seq(project_id) if after_seq is None else after_seq
    # Gives the browser an id to resume from, even if nothing happens before it reconnects.
    yield f"id: {seq}\nevent: ready\ndata: {{}}\n\n"
    started = quiet_since = loop.time()
    while True:
        for event in await storage.list_project_events(project_id, seq):
            seq = event.seq
            payload = event.model_dump(mode="json", exclude={"project_id"})
            yield f"id: {seq}\nevent: project\ndata: {json.dumps(payload)}\n\n"
            quiet_since = loop.time()
        if loop.time() - started >= lasts_s:
            return
        if loop.time() - quiet_since >= KEEPALIVE_S:
            yield ": keepalive\n\n"
            quiet_since = loop.time()
        await asyncio.sleep(PROJECT_POLL_S)
