"""Memory graph data model: items, links and their history (issue #3).

Every item records where it came from (`source`), how sure the writer was
(`confidence`), and its lifecycle (`status`), so an agent knows what it knows,
why, and where it came from.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class MemoryKind(StrEnum):
    GOAL = "goal"  # projects and goals
    DECISION = "decision"  # what was decided, why, alternatives rejected
    FILE = "file"  # an important file or document and what it is for
    EXPERIENCE = "experience"  # what worked in earlier runs, timings, costs
    MISTAKE = "mistake"  # error -> cause -> fix
    FACT = "fact"  # anything else worth knowing


class MemoryStatus(StrEnum):
    ACTIVE = "active"
    # Written by an agent with low confidence, or overlapping a decision: waits for the user.
    PROPOSED = "proposed"
    SUPERSEDED = "superseded"
    DISPUTED = "disputed"
    DELETED = "deleted"


# Statuses agents see in recall and briefs. Disputed items are shown, flagged.
RECALLABLE = frozenset({MemoryStatus.ACTIVE, MemoryStatus.DISPUTED})


class EdgeKind(StrEnum):
    DEPENDS_ON = "depends_on"
    BLOCKS = "blocks"
    CONTINUES = "continues"
    DECIDED_BY = "decided_by"
    CONTRADICTS = "contradicts"
    SUPERSEDES = "supersedes"
    RELATES_TO = "relates_to"


class SourceType(StrEnum):
    USER = "user"
    AGENT = "agent"
    RUN = "run"
    TOOL = "tool"
    FILE = "file"


class MemorySource(BaseModel):
    """Where an item came from: who wrote it, in which run, and from what."""

    type: SourceType
    run_id: str | None = None
    agent: str | None = None
    # A tool call id, file path or URL the fact was taken from.
    ref: str | None = None

    def describe(self) -> str:
        parts = [self.type.value]
        if self.agent:
            parts.append(self.agent)
        if self.run_id:
            parts.append(f"task {self.run_id[:8]}")
        if self.ref:
            parts.append(self.ref)
        return " · ".join(parts)


class MemoryItem(BaseModel):
    id: str
    workspace: str
    kind: MemoryKind
    title: str
    body: str = ""
    # Workspace-relative files or folders ("src/api/") the item is about.
    paths: list[str] = Field(default_factory=list)
    source: MemorySource
    confidence: float = Field(ge=0.0, le=1.0)
    status: MemoryStatus = MemoryStatus.ACTIVE
    created_at: datetime
    updated_at: datetime
    # A person shared it with the project: every folder of the project sees it (ADR 0044).
    shared: bool = False
    # Who was signed in when it was written; empty in local mode.
    author: str = ""


class MemoryEdge(BaseModel):
    id: str
    workspace: str
    src: str
    dst: str
    kind: EdgeKind
    source: MemorySource
    created_at: datetime


class MemoryChange(BaseModel):
    """One entry in an item's history."""

    id: int
    item_id: str
    at: datetime
    actor: str
    action: str
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None


class Recalled(BaseModel):
    """An item chosen for an agent, with the score and the reason it was included."""

    item: MemoryItem
    score: float
    reason: str
