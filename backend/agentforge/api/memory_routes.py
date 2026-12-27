"""HTTP routes for the memory graph (Memory page): items, links, history and recall preview."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, StringConstraints

from agentforge.identity import session_user
from agentforge.memory.models import (
    EdgeKind,
    MemoryChange,
    MemoryEdge,
    MemoryItem,
    MemoryKind,
    MemorySource,
    MemoryStatus,
    Recalled,
    SourceType,
)
from agentforge.memory.service import (
    DEFAULT_RECALL_TOKENS,
    MAX_BODY_CHARS,
    MAX_PATHS,
    MAX_TITLE_CHARS,
    MemoryDraft,
)
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
WorkspacePath = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
ItemId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
USER = MemorySource(type=SourceType.USER)


class MemoryCreate(BaseModel):
    workspace: WorkspacePath
    kind: MemoryKind
    title: Annotated[str, StringConstraints(max_length=MAX_TITLE_CHARS)]
    body: Annotated[str, StringConstraints(max_length=MAX_BODY_CHARS)] = ""
    paths: list[str] = Field(default_factory=list, max_length=MAX_PATHS)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    status: MemoryStatus | None = None
    shared: bool = False


class MemoryUpdate(BaseModel):
    title: Annotated[str, StringConstraints(max_length=MAX_TITLE_CHARS)] | None = None
    body: Annotated[str, StringConstraints(max_length=MAX_BODY_CHARS)] | None = None
    kind: MemoryKind | None = None
    paths: list[str] | None = Field(default=None, max_length=MAX_PATHS)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    status: MemoryStatus | None = None
    # True shares a confirmed item with every folder of the project; False takes it back.
    shared: bool | None = None


class MemoryList(BaseModel):
    engine: str
    items: list[MemoryItem]
    # Items waiting for the user, whatever the filters.
    proposed: int


class MemoryDetail(BaseModel):
    item: MemoryItem
    history: list[MemoryChange]
    links: list[MemoryEdge]


class LinkCreate(BaseModel):
    workspace: WorkspacePath
    src: ItemId
    dst: ItemId
    kind: EdgeKind


class RecallRequest(BaseModel):
    workspace: WorkspacePath
    text: Annotated[str, StringConstraints(max_length=4_000)]
    paths: list[str] = Field(default_factory=list, max_length=MAX_PATHS)
    budget_tokens: int = Field(default=DEFAULT_RECALL_TOKENS, ge=100, le=8_000)


def _actor() -> str:
    """Who to name in an item's history: the signed-in person, else just "user"."""
    user = session_user()
    return user.name if user else "user"


async def _workspace(services: Services, raw: str) -> str:
    """A memory workspace must be a valid workspace folder (absolute, existing, in the roots)."""
    return str(await services.workspaces.resolve_path(raw))


# Links and recall come before /memory/{item_id} so their paths aren't read as ids.


@router.get("/api/v1/memory/links", response_model=list[MemoryEdge])
async def list_links(workspace: WorkspacePath, services: ServicesDep) -> list[MemoryEdge]:
    return await services.memory.edges(await _workspace(services, workspace))


@router.post("/api/v1/memory/links", response_model=MemoryEdge, status_code=201)
async def create_link(body: LinkCreate, services: ServicesDep) -> MemoryEdge:
    workspace = await _workspace(services, body.workspace)
    return await services.memory.link(workspace, body.src, body.dst, body.kind, USER)


@router.delete("/api/v1/memory/links/{edge_id}", status_code=204)
async def delete_link(edge_id: ItemId, services: ServicesDep) -> Response:
    await services.memory.unlink(edge_id)
    return Response(status_code=204)


@router.post("/api/v1/memory/recall", response_model=list[Recalled])
async def preview_recall(body: RecallRequest, services: ServicesDep) -> list[Recalled]:
    """What agents would be given for this text: the same ranking and budget as a task."""
    return await services.memory.recall(
        await _workspace(services, body.workspace),
        body.text,
        body.paths,
        budget_tokens=body.budget_tokens,
    )


@router.get("/api/v1/memory", response_model=MemoryList)
async def list_memory(
    services: ServicesDep,
    workspace: WorkspacePath,
    kind: MemoryKind | None = None,
    status: MemoryStatus | None = None,
    min_confidence: Annotated[float, Query(ge=0.0, le=1.0)] = 0.0,
    q: Annotated[str, Query(max_length=200)] = "",
) -> MemoryList:
    memory = services.memory
    workspace = await _workspace(services, workspace)
    items = await memory.list(
        workspace, kind=kind, status=status, min_confidence=min_confidence, query=q
    )
    proposed = await memory.list(workspace, status=MemoryStatus.PROPOSED)
    return MemoryList(engine=memory.engine, items=items, proposed=len(proposed))


@router.post("/api/v1/memory", response_model=MemoryItem, status_code=201)
async def create_memory(body: MemoryCreate, services: ServicesDep) -> MemoryItem:
    draft = MemoryDraft(
        kind=body.kind,
        title=body.title,
        body=body.body,
        paths=body.paths,
        confidence=body.confidence,
        status=body.status,
        shared=body.shared,
    )
    return await services.memory.create(await _workspace(services, body.workspace), draft, USER)


@router.get("/api/v1/memory/{item_id}", response_model=MemoryDetail)
async def get_memory(
    item_id: ItemId, services: ServicesDep, workspace: WorkspacePath | None = None
) -> MemoryDetail:
    memory = services.memory
    item = await memory.get(item_id)
    # A shared item's links differ by folder: show the ones of the folder being looked at.
    folder = await _workspace(services, workspace) if workspace else item.workspace
    links = [e for e in await memory.edges(folder) if item_id in (e.src, e.dst)]
    return MemoryDetail(item=item, history=await memory.history(item_id), links=links)


@router.patch("/api/v1/memory/{item_id}", response_model=MemoryItem)
async def update_memory(item_id: ItemId, body: MemoryUpdate, services: ServicesDep) -> MemoryItem:
    return await services.memory.update(
        item_id,
        actor=_actor(),
        title=body.title,
        body=body.body,
        kind=body.kind,
        paths=body.paths,
        confidence=body.confidence,
        status=body.status,
        shared=body.shared,
    )


@router.delete("/api/v1/memory/{item_id}", status_code=204)
async def delete_memory(item_id: ItemId, services: ServicesDep, purge: bool = False) -> Response:
    await services.memory.delete(item_id, actor=_actor(), purge=purge)
    return Response(status_code=204)
