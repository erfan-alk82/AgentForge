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

from agentforge.identity import ProjectScope, current_scope
from agentforge.memory.models import (
    EdgeKind,
    MemoryEdge,
    MemoryItem,
    MemoryKind,
    MemorySource,
    MemoryStatus,
    SourceType,
)
from agentforge.models import (
    AgentRecord,
    AgentRole,
    ApprovalRecord,
    ApprovalStatus,
    AuditEntry,
    ChatMessageRecord,
    ChatRecord,
    CiCheck,
    CiWatch,
    Deployment,
    ProjectRecord,
    ProviderKind,
    ProviderRecord,
    RunRecord,
    RunStatus,
    SkillRecord,
    WorkspaceRecord,
    utcnow,
)
from agentforge.storage import PostgresStorage, SqliteStorage
from agentforge.storage_contract import INTERRUPTED, StorageBackend

pytestmark = pytest.mark.sqlite_only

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


def _memory_item(
    item_id: str, status: MemoryStatus = MemoryStatus.ACTIVE, minute: int = 0
) -> MemoryItem:
    return MemoryItem(
        id=item_id,
        workspace="/ws",
        kind=MemoryKind.DECISION,
        title=f"Item {item_id}",
        body="because",
        paths=["src/"],
        source=MemorySource(type=SourceType.USER),
        confidence=0.8,
        status=status,
        created_at=_at(minute),
        updated_at=_at(minute),
    )


def _memory_edge(edge_id: str, src: str, dst: str, minute: int = 0) -> MemoryEdge:
    return MemoryEdge(
        id=edge_id,
        workspace="/ws",
        src=src,
        dst=dst,
        kind=EdgeKind.RELATES_TO,
        source=MemorySource(type=SourceType.USER),
        created_at=_at(minute),
    )


@pytest.mark.anyio
async def test_memory_items_keep_a_history_of_their_changes(storage: StorageBackend) -> None:
    first = _memory_item("m1")
    await storage.save_memory_item(first, actor="user", action="created", at=_at(0))
    edited = first.model_copy(update={"title": "New title", "updated_at": _at(5)})
    await storage.save_memory_item(edited, actor="agent", action="edited", before=first, at=_at(5))

    stored = await storage.get_memory_item("m1")
    history = await storage.memory_history("m1")

    assert stored is not None and stored.title == "New title"
    assert stored.source == first.source and stored.paths == ["src/"]
    assert [change.action for change in history] == ["edited", "created"]
    assert history[0].before is not None and history[0].before["title"] == "Item m1"
    assert history[0].after is not None and history[0].after["title"] == "New title"
    assert history[1].before is None


@pytest.mark.anyio
async def test_deleted_memory_items_are_hidden_unless_asked_for(storage: StorageBackend) -> None:
    await storage.save_memory_item(_memory_item("old", minute=0), actor="u", action="a", at=_at(0))
    await storage.save_memory_item(_memory_item("new", minute=9), actor="u", action="a", at=_at(9))
    gone = _memory_item("gone", MemoryStatus.DELETED, minute=5)
    await storage.save_memory_item(gone, actor="u", action="a", at=_at(5))

    visible = await storage.list_memory_items("/ws")
    everything = await storage.list_memory_items("/ws", include_deleted=True)

    assert [item.id for item in visible] == ["new", "old"]
    assert [item.id for item in everything] == ["new", "gone", "old"]
    assert await storage.list_memory_items("/elsewhere") == []


@pytest.mark.anyio
async def test_purging_a_memory_item_leaves_only_the_record_of_the_purge(
    storage: StorageBackend,
) -> None:
    for item_id in ("m1", "m2"):
        await storage.save_memory_item(_memory_item(item_id), actor="u", action="a", at=_at(0))
    await storage.add_memory_edge(_memory_edge("e1", "m1", "m2"))
    await storage.add_memory_edge(_memory_edge("e2", "m2", "m1"))
    await storage.add_memory_edge(_memory_edge("e3", "m2", "m3"))

    await storage.purge_memory_item("m1", actor="user", at=_at(7))

    history = await storage.memory_history("m1")
    assert await storage.get_memory_item("m1") is None
    assert await storage.get_memory_item("m2") is not None
    assert [edge.id for edge in await storage.list_memory_edges("/ws")] == ["e3"]
    assert [change.action for change in history] == ["purged"]
    assert history[0].before is None and history[0].after is None


@pytest.mark.anyio
async def test_memory_links_are_unique_and_can_be_removed(storage: StorageBackend) -> None:
    added = await storage.add_memory_edge(_memory_edge("e1", "a", "b", minute=2))
    again = await storage.add_memory_edge(_memory_edge("e2", "a", "b", minute=3))
    await storage.add_memory_edge(_memory_edge("e3", "b", "c", minute=1))

    listed = await storage.list_memory_edges("/ws")
    removed = await storage.remove_memory_edge("e1")
    missing = await storage.remove_memory_edge("e1")

    assert (added, again) == (True, False)
    assert [edge.id for edge in listed] == ["e3", "e1"]
    assert removed is not None and (removed.src, removed.dst) == ("a", "b")
    assert missing is None
    assert [edge.id for edge in await storage.list_memory_edges("/ws")] == ["e3"]


@pytest.mark.anyio
async def test_the_audit_log_keeps_entries_per_project(storage: StorageBackend) -> None:
    request = AuditEntry(
        at=_at(0), actor_id="u", actor="ann", project_id="a", method="POST", path="/x", status=200
    )
    action = request.model_copy(
        update={"method": "", "action": "run_command", "detail": "ls", "duration_ms": 5}
    )
    await storage.add_audit(request)
    await storage.add_audit(action)
    await storage.add_audit(action.model_copy(update={"project_id": "b"}))

    mine = await storage.list_audit("a", 10)
    actions = await storage.list_audit("a", 10, actions_only=True)

    seen = [(e.action, e.detail, e.duration_ms) for e in mine]

    assert seen == [("run_command", "ls", 5), ("", "", 0)]
    assert [e.project_id for e in actions] == ["a"]
    assert len(await storage.list_audit(None, 10, actions_only=True)) == 2


@pytest.mark.anyio
async def test_shared_memory_is_listed_in_other_folders_of_the_same_project_only(
    storage: StorageBackend,
) -> None:
    ours = _memory_item("ours").model_copy(update={"shared": True, "author": "alice"})
    private = _memory_item("private")
    both = _memory_item("also").model_copy(update={"shared": True})
    scope = current_scope.set(ProjectScope("p1", "member"))
    try:
        for item in (ours, private, both):
            await storage.save_memory_item(item, actor="u", action="a", at=_at(0))
        await storage.add_memory_edge(_memory_edge("team", "ours", "also"))
        await storage.add_memory_edge(_memory_edge("mine", "ours", "private"))
        listed = await storage.list_memory_items("/elsewhere")
        links = await storage.list_memory_edges("/elsewhere")
    finally:
        current_scope.reset(scope)
    scope = current_scope.set(ProjectScope("p2", "member"))
    try:
        other_project = await storage.list_memory_items("/elsewhere")
        other_links = await storage.list_memory_edges("/elsewhere")
    finally:
        current_scope.reset(scope)

    assert sorted(item.id for item in listed) == ["also", "ours"]
    assert next(item for item in listed if item.id == "ours").author == "alice"
    # A link to something that stayed private must not travel.
    assert [edge.id for edge in links] == ["team"]
    assert other_project == [] and other_links == []
    # Outside a request, a folder that belongs to no project gets nothing shared.
    assert await storage.list_memory_items("/elsewhere") == []


@pytest.mark.anyio
async def test_the_memory_stamp_moves_with_items_and_links(storage: StorageBackend) -> None:
    stamps = [await storage.memory_stamp()]
    await storage.save_memory_item(_memory_item("a"), actor="u", action="a", at=_at(0))
    stamps.append(await storage.memory_stamp())
    await storage.save_memory_item(_memory_item("b"), actor="u", action="a", at=_at(0))
    stamps.append(await storage.memory_stamp())
    await storage.add_memory_edge(_memory_edge("e", "a", "b"))
    stamps.append(await storage.memory_stamp())
    await storage.remove_memory_edge("e")
    stamps.append(await storage.memory_stamp())
    await storage.purge_memory_item("a", actor="u", at=_at(1))
    stamps.append(await storage.memory_stamp())

    assert all(before != after for before, after in zip(stamps, stamps[1:], strict=False))


@pytest.mark.anyio
async def test_a_watched_commit_is_claimed_once(storage: StorageBackend) -> None:
    watch = CiWatch(
        id="default:o/r#1",
        project_id="default",
        user_id="local",
        task_id="t",
        repo="o/r",
        number=1,
        url="https://github.com/o/r/pull/1",
        branch="work",
        head_sha="a" * 40,
        checks=[CiCheck(name="test", outcome="failed")],
        since=_at(0),
        next_check_at=_at(1),
        interval_s=30,
        created_at=_at(0),
        updated_at=_at(0),
    )
    await storage.save_ci_watch(watch)

    assert await storage.get_ci_watch(watch.id) == watch
    assert not await storage.claim_ci_watch(watch.id, "b" * 40)
    assert await storage.claim_ci_watch(watch.id, watch.head_sha)
    assert not await storage.claim_ci_watch(watch.id, watch.head_sha)
    [claimed] = await storage.list_ci_watches(active=True)
    assert (claimed.status, claimed.attempts, claimed.fix_run_id) == ("fixing", 1, None)
    await storage.save_ci_watch(claimed.model_copy(update={"status": "handed_over"}))
    assert await storage.list_ci_watches(active=True) == []
    assert len(await storage.list_ci_watches()) == 1


@pytest.mark.anyio
async def test_erasing_a_project_counts_then_deletes_and_records_it(
    storage: StorageBackend,
) -> None:
    await storage.add_workspace(WorkspaceRecord(id="w", name="w", path="/ws", created_at=_at(0)))
    fresh = ProjectRecord(id="default", name="Default", created_at=_at(0))
    entry = AuditEntry(
        at=_at(0), actor_id="u", actor="ann", project_id="default", method="POST", path="/x",
        status=200, action="data.erase",
    )  # fmt: skip

    counts, running = await storage.erase_counts("default")
    assert counts["workspaces"] == 1 and running == 0
    assert await storage.list_workspaces()

    deleted = await storage.erase_data("default", fresh=fresh, audit=entry)

    assert deleted["workspaces"] == 1
    assert await storage.list_workspaces() == []
    assert [e.action for e in await storage.list_audit("default", 10)] == ["data.erase"]


@pytest.mark.anyio
async def test_a_deployment_is_recorded_once_and_one_runs_at_a_time(
    storage: StorageBackend,
) -> None:
    now = utcnow()
    first = Deployment(
        id="d1",
        project_id="default",
        kind="deploy",
        repo="o/r",
        sha="abc1234",
        workspace="/w",
        config_digest="x",
        created_at=now,
        updated_at=now,
    )
    second = first.model_copy(update={"id": "d2"})

    assert await storage.add_deployment(first) is True
    assert await storage.add_deployment(first) is False
    await storage.add_deployment(second)
    assert await storage.claim_deployment("d1", "owner") is True
    assert await storage.claim_deployment("d2", "owner") is False

    await storage.fail_running_deployments("stopped")

    assert (await storage.get_deployment("d1")).status == "failed"
    assert len(await storage.list_deployments("default")) == 2
    await storage.save_deployment(second.model_copy(update={"status": "rejected"}))
    assert (await storage.get_deployment("d2")).status == "rejected"
