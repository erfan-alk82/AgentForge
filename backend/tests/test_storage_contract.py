"""Behaviour every storage backend must have (ADR 0015).

Each backend in BACKENDS runs the same tests. A new backend is added to that table and has to
pass them unchanged. The PostgreSQL run needs a server: set AGENTFORGE_TEST_DATABASE_URL (see
tests/conftest.py); without it those tests are skipped.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from agentforge.models import (
    AgentRecord,
    AgentRole,
    ApprovalRecord,
    ApprovalStatus,
    ChatMessageRecord,
    ChatRecord,
    ProviderKind,
    ProviderRecord,
    RunRecord,
    RunStatus,
    SkillRecord,
    WorkspaceRecord,
)
from agentforge.storage import PostgresStorage, SqliteStorage
from agentforge.storage_contract import INTERRUPTED, StorageBackend

BACKENDS: dict[str, Callable[[pytest.FixtureRequest, Path], StorageBackend]] = {
    "sqlite": lambda request, tmp_path: SqliteStorage(tmp_path / "contract.db"),
    "postgres": lambda request, tmp_path: PostgresStorage(request.getfixturevalue("pg_schema_url")),
}


@pytest.fixture(params=sorted(BACKENDS))
def storage(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[StorageBackend]:
    store = BACKENDS[request.param](request, tmp_path)
    yield store
    store.close()


def _at(minutes: int) -> datetime:
    return datetime(2026, 1, 1, 12, 0, 0).astimezone() + timedelta(minutes=minutes)


def _provider(
    provider_id: str, minute: int = 0, fallback_provider_id: str | None = None
) -> ProviderRecord:
    return ProviderRecord(
        id=provider_id,
        name=f"Provider {provider_id}",
        kind=ProviderKind.OPENAI_COMPATIBLE,
        base_url="http://localhost:11434/v1",
        model="m",
        created_at=_at(minute),
        fallback_provider_id=fallback_provider_id,
    )


def _run(run_id: str, status: RunStatus = RunStatus.RUNNING, minute: int = 0) -> RunRecord:
    return RunRecord(
        id=run_id,
        task=f"task {run_id}",
        provider_id="p1",
        workspace="/ws",
        status=status,
        created_at=_at(minute),
        updated_at=_at(minute + 2),
    )


def _skill(skill_id: str) -> SkillRecord:
    return SkillRecord(
        id=skill_id,
        name=skill_id,
        description="d",
        body="b",
        source="custom",
        installed_at=_at(0),
    )


def test_the_contract_lists_every_public_storage_method() -> None:
    def public(cls: type) -> set[str]:
        return {
            name
            for name, _ in inspect.getmembers(cls, inspect.isfunction)
            if not name.startswith("_")
        }

    assert public(SqliteStorage) == public(StorageBackend)


def test_backends_satisfy_the_contract(storage: StorageBackend) -> None:
    assert isinstance(storage, StorageBackend)


@pytest.mark.anyio
async def test_providers_are_listed_oldest_first_and_updated(storage: StorageBackend) -> None:
    await storage.add_provider(_provider("b", minute=5))
    await storage.add_provider(_provider("a", minute=1))
    renamed = _provider("a", minute=1).model_copy(update={"name": "Renamed"})
    await storage.update_provider(renamed)

    listed = await storage.list_providers()

    assert [p.id for p in listed] == ["a", "b"]
    assert listed[0].name == "Renamed"


@pytest.mark.anyio
async def test_deleting_a_provider_clears_the_fallbacks_that_pointed_to_it(
    storage: StorageBackend,
) -> None:
    await storage.add_provider(_provider("main"))
    await storage.add_provider(_provider("backup", minute=1, fallback_provider_id="main"))

    await storage.delete_provider("main")
    backup = await storage.get_provider("backup")

    assert await storage.get_provider("main") is None
    assert backup is not None and backup.fallback_provider_id is None


@pytest.mark.anyio
async def test_provider_usage_adds_up_per_day(storage: StorageBackend) -> None:
    await storage.add_provider_usage("p1", "2026-01-01", 10, 5, 0.25)
    await storage.add_provider_usage("p1", "2026-01-01", 20, 7, 0.5)
    await storage.add_provider_usage("p1", "2026-01-02", 1, 1, 0.0)

    usage = (await storage.provider_usage("2026-01-01"))["p1"]

    assert (usage.requests, usage.input_tokens, usage.output_tokens) == (2, 30, 12)
    assert usage.cost == pytest.approx(0.75)


@pytest.mark.anyio
async def test_events_are_numbered_per_run_from_one(storage: StorageBackend) -> None:
    first = await storage.add_event("r1", "run.started", {"a": 1})
    second = await storage.add_event("r1", "step", {"b": [1, 2]})
    other = await storage.add_event("r2", "run.started", {})

    after_first = await storage.list_events("r1", after_seq=1)

    assert (first.seq, second.seq, other.seq) == (1, 2, 1)
    assert [event.seq for event in after_first] == [2]
    assert after_first[0].data == {"b": [1, 2]}


@pytest.mark.anyio
async def test_interrupted_runs_fail_and_waiting_approvals_expire(
    storage: StorageBackend,
) -> None:
    await storage.add_run(_run("active"))
    await storage.add_run(_run("done", RunStatus.COMPLETED, minute=1))
    await storage.add_approval(
        ApprovalRecord(
            id="a1",
            run_id="active",
            tool="run_command",
            arguments={"command": "ls"},
            status=ApprovalStatus.PENDING,
            created_at=_at(0),
        )
    )

    interrupted = await storage.fail_interrupted_runs()

    run = await storage.get_run("active")
    finished = await storage.get_run("done")
    approval = await storage.get_approval("a1")
    assert interrupted == ["active"]
    assert run is not None and run.status is RunStatus.FAILED and run.error == INTERRUPTED
    assert finished is not None and finished.status is RunStatus.COMPLETED
    assert approval is not None and approval.status is ApprovalStatus.EXPIRED


@pytest.mark.anyio
async def test_status_update_keeps_the_result_when_none_is_given(storage: StorageBackend) -> None:
    await storage.add_run(_run("r1"))
    await storage.update_run_status("r1", RunStatus.COMPLETED, result="all done")
    await storage.update_run_status("r1", RunStatus.FAILED, error="late failure")

    run = await storage.get_run("r1")

    assert run is not None and (run.result, run.error) == ("all done", "late failure")


@pytest.mark.anyio
async def test_run_statistics(storage: StorageBackend) -> None:
    await storage.add_provider(_provider("p1"))
    await storage.add_run(_run("ok", RunStatus.RUNNING, minute=0))
    await storage.add_run(_run("bad", RunStatus.RUNNING, minute=1))
    await storage.update_run_status("ok", RunStatus.COMPLETED, result="x")
    await storage.update_run_status("bad", RunStatus.FAILED, error="boom")
    await storage.update_run_usage("ok", 100, 50)
    await storage.update_run_usage("bad", 10, 5)

    stats = await storage.run_statistics(since="2000-01-01", failures=5)

    assert stats["total_runs"] == 2
    assert stats["runs_by_status"] == {"completed": 1, "failed": 1}
    assert stats["tokens"] == {"input": 110, "output": 55}
    assert stats["by_provider"][0]["name"] == "Provider p1"
    assert stats["by_provider"][0]["runs"] == 2
    assert stats["avg_duration_s"] is not None and stats["avg_duration_s"] >= 0
    assert [row["failed"] for row in stats["activity"]] == [1]
    assert [row["id"] for row in stats["recent_failures"]] == ["bad"]


@pytest.mark.anyio
async def test_checkpoints_round_trip(storage: StorageBackend) -> None:
    await storage.save_checkpoint_setup("r1", {"agents": ["a"]})
    await storage.save_checkpoint_state("r1", {"done": ["a"]})

    assert await storage.get_checkpoint("r1") == ({"agents": ["a"]}, {"done": ["a"]})
    assert await storage.checkpointed_run_ids() == {"r1"}
    await storage.drop_checkpoint("r1")
    assert await storage.get_checkpoint("r1") is None


@pytest.mark.anyio
async def test_saving_again_replaces_the_record(storage: StorageBackend) -> None:
    agent = AgentRecord(id="ag", name="One", role=AgentRole.EXECUTOR, created_at=_at(0))
    await storage.save_agent(agent)
    await storage.save_agent(agent.model_copy(update={"name": "Two", "tools": ["read_file"]}))

    agents = await storage.list_agents()
    await storage.set_setting("theme", {"dark": True})
    await storage.set_setting("theme", {"dark": False})

    assert [(a.name, a.tools) for a in agents] == [("Two", ["read_file"])]
    assert await storage.get_setting("theme") == {"dark": False}
    assert await storage.get_setting("missing") is None


@pytest.mark.anyio
async def test_skill_versions_keep_only_the_newest(storage: StorageBackend) -> None:
    skill = _skill("s1")
    for _ in range(4):
        await storage.add_skill_version(skill, keep=2)

    versions = await storage.list_skill_versions("s1")

    assert len(versions) == 2
    assert versions[0][0] > versions[1][0]


@pytest.mark.anyio
async def test_skills_come_back_in_the_requested_order(storage: StorageBackend) -> None:
    for skill_id in ("a", "b", "c"):
        await storage.save_skill(_skill(skill_id))

    found = await storage.get_skills(["c", "missing", "a"])

    assert [skill.id for skill in found] == ["c", "a"]


@pytest.mark.anyio
async def test_chat_messages_keep_their_order_and_go_with_the_chat(
    storage: StorageBackend,
) -> None:
    await storage.save_chat(
        ChatRecord(id="c1", title="t", provider_id="p1", created_at=_at(0), updated_at=_at(0))
    )
    for minute, text in enumerate(["first", "second", "third"]):
        await storage.add_chat_message(
            ChatMessageRecord(
                id=f"m{3 - minute}",
                chat_id="c1",
                role="user",
                content=text,
                created_at=_at(minute),
            )
        )

    messages = await storage.list_chat_messages("c1")
    await storage.delete_chat("c1")

    assert [m.content for m in messages] == ["first", "second", "third"]
    assert await storage.list_chat_messages("c1") == []
    assert await storage.get_chat("c1") is None


@pytest.mark.anyio
async def test_workspaces_are_found_by_path_and_listed_by_recent_use(
    storage: StorageBackend,
) -> None:
    for name, minute in (("old", 0), ("new", 1), ("never", 2)):
        await storage.add_workspace(
            WorkspaceRecord(id=name, name=name, path=f"/ws/{name}", created_at=_at(minute))
        )
    await storage.touch_workspace("old")
    await storage.touch_workspace("new")

    listed = await storage.list_workspaces()
    found = await storage.find_workspace_by_path("/ws/never")

    assert listed[-1].id == "never"
    assert {w.id for w in listed[:2]} == {"old", "new"}
    assert found is not None and found.id == "never"
