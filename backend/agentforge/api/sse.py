"""Server-Sent Events stream of a run's events: replay, then follow live."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from agentforge.agent.run_manager import TERMINAL_EVENTS, RunManager
from agentforge.models import RunEvent
from agentforge.storage_contract import StorageBackend

KEEPALIVE_S = 15.0


def format_sse(event: RunEvent) -> str:
    payload = {
        "seq": event.seq,
        "type": event.type,
        "data": event.data,
        "created_at": event.created_at.isoformat(),
    }
    return f"id: {event.seq}\nevent: run\ndata: {json.dumps(payload)}\n\n"


async def stream_run_events(
    runs: RunManager, storage: StorageBackend, run_id: str, after_seq: int
) -> AsyncIterator[str]:
    # Subscribe before replaying so no event falls between the two.
    queue = runs.bus.subscribe(run_id)
    try:
        last_seq = after_seq
        # Replay everything: a resumed run goes on after its earlier `run.failed`.
        for event in await storage.list_events(run_id, after_seq):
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
            yield format_sse(event)
            last_seq = event.seq
            if event.type in TERMINAL_EVENTS:
                return
    finally:
        runs.bus.unsubscribe(run_id, queue)
