"""Live sync (#73): ordered project events, catch-up, and what teammates may read."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from agentforge.api.sse import shared_event, stream_project_events
from agentforge.identity import Principal, ProjectScope, current_principal, current_scope
from agentforge.models import ChatRecord, ProjectRecord, RunRecord, RunStatus, utcnow
from agentforge.projects import ProjectService
from agentforge.storage import Storage


def _run_record() -> RunRecord:
    now = utcnow()
    return RunRecord(
        id=uuid.uuid4().hex,
        task="a secret task text",
        provider_id="p",
        workspace="w",
        status=RunStatus.RUNNING,
        created_at=now,
        updated_at=now,
    )


async def _collect(storage: Storage, project: str, after: int | None) -> list[dict[str, object]]:
    found = []
    async for block in stream_project_events(storage, project, after, lasts_s=0):
        if "event: project" in block:
            found.append(json.loads(block.split("data: ", 1)[1]))
    return found


@pytest.mark.anyio
async def test_events_are_ordered_and_a_client_catches_up(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "a.db")
    try:
        run = await storage.add_run(_run_record())
        seen = await _collect(storage, "default", 0)
        await storage.update_run_status(run.id, RunStatus.COMPLETED, result="done")
        missed = await _collect(storage, "default", seen[-1]["seq"])  # type: ignore[arg-type]
        elsewhere = await _collect(storage, "other", 0)
    finally:
        storage.close()

    assert [e["kind"] for e in seen] == ["run.created"]
    assert [(e["kind"], e["seq"]) for e in missed] == [("run.changed", 2)]
    assert elsewhere == []
    assert "secret task text" not in json.dumps(seen + missed)


@pytest.mark.anyio
async def test_chats_and_transcripts_are_private_until_the_project_shares(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "a.db")
    projects = ProjectService(storage)
    now = utcnow()

    def act_as(name: str) -> None:
        current_principal.set(Principal(name, name))
        current_scope.set(ProjectScope("p", "member"))

    try:
        await storage.save_project(ProjectRecord(id="p", name="P", created_at=now))
        act_as("max")
        chat = ChatRecord(id="c", title="t", provider_id="p", created_at=now, updated_at=now)
        await storage.save_chat(chat)
        run = await storage.add_run(_run_record())

        act_as("olga")
        assert await storage.list_chats() == []
        assert await storage.get_chat("c") is None
        assert await storage.get_run(run.id) is not None
        assert not await projects.sees_transcript(run)

        await projects.set_share_transcripts("p", True)
        assert [c.id for c in await storage.list_chats()] == ["c"]
        assert await projects.sees_transcript(run)
    finally:
        current_principal.set(None)
        current_scope.set(None)
        storage.close()


def test_teammates_see_progress_but_not_the_conversation() -> None:
    assert shared_event("run.completed") and shared_event("approval.requested")
    assert shared_event("plan.created")
    for private in ("assistant.message", "tool.call", "tool.result", "memory.recalled"):
        assert not shared_event(private)
