"""One place for every pending approval: what is asked, by which agent, in which task.

Approvals are stored without context; the run's events have it. The `approval.requested`
event names the tool call, and the matching `tool.call` event carries the acting agent
(and workflow node) and the preview the user needs to decide: a diff or the command.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from agentforge.errors import AppError
from agentforge.models import ApprovalRecord, ApprovalStatus, RunEvent, RunStatus
from agentforge.storage_contract import StorageBackend

MAX_BATCH = 50


@dataclass(frozen=True)
class InboxItem:
    approval: ApprovalRecord
    run_task: str
    workspace: str
    run_status: RunStatus
    agent: str | None
    node: str | None
    preview: str | None
    agent_name: str | None = None
    warnings: tuple[str, ...] = ()
    approval_reason: str | None = None


@dataclass(frozen=True)
class BatchResult:
    approval_id: str
    ok: bool
    status: ApprovalStatus | None = None
    error: str | None = None


async def pending_items(storage: StorageBackend) -> list[InboxItem]:
    """Pending approvals, oldest first, with their task, agent and preview."""
    approvals = await storage.list_approvals(ApprovalStatus.PENDING)
    by_run: dict[str, list[ApprovalRecord]] = {}
    for approval in approvals:
        by_run.setdefault(approval.run_id, []).append(approval)

    items: list[InboxItem] = []
    for run_id, run_approvals in by_run.items():
        run = await storage.get_run(run_id)
        if run is None:
            continue
        context = _call_context(await storage.list_events(run_id))
        for approval in run_approvals:
            call = context.get(approval.id, {})
            items.append(
                InboxItem(
                    approval=approval,
                    run_task=run.task,
                    workspace=run.workspace,
                    run_status=run.status,
                    agent=call.get("agent"),
                    node=call.get("node"),
                    preview=call.get("preview"),
                    agent_name=call.get("agent_name"),
                    warnings=tuple(call.get("warnings") or ()),
                    approval_reason=call.get("approval_reason"),
                )
            )
    items.sort(key=lambda item: item.approval.created_at)
    return items


def _call_context(events: list[RunEvent]) -> dict[str, dict[str, Any]]:
    """approval_id → data of the tool.call it asks about (the latest before the request)."""
    # Call ids are only unique per agent: parallel branches can both send "call_0".
    last_call: dict[tuple[Any, str], dict[str, Any]] = {}
    latest: dict[str, dict[str, Any]] = {}  # for requests recorded without an agent
    context: dict[str, dict[str, Any]] = {}
    for event in events:
        call_id = event.data.get("call_id")
        if not isinstance(call_id, str):
            continue
        if event.type == "tool.call":
            last_call[event.data.get("node"), call_id] = latest[call_id] = event.data
        elif event.type == "approval.requested":
            approval_id = event.data.get("approval_id")
            if isinstance(approval_id, str):
                node = event.data.get("node")
                found = last_call.get((node, call_id)) if node else latest.get(call_id)
                context[approval_id] = found or {}
    return context


class Decider(Protocol):
    """What decides one approval (RunManager.decide)."""

    async def decide(
        self, approval_id: str, approve: bool, reason: str | None
    ) -> ApprovalRecord: ...


async def decide_many(
    decider: Decider, approval_ids: list[str], *, approve: bool, reason: str | None
) -> list[BatchResult]:
    """Decide each approval on its own; one that is gone or decided doesn't stop the rest."""
    results: list[BatchResult] = []
    for approval_id in dict.fromkeys(approval_ids):  # once each, in the given order
        try:
            decided = await decider.decide(approval_id, approve, reason)
        except AppError as exc:
            results.append(BatchResult(approval_id, ok=False, error=exc.message))
        else:
            results.append(BatchResult(approval_id, ok=True, status=decided.status))
    return results
