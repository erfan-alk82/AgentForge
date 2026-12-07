"""HTTP routes for workflows (agent graphs) and skills (ECC catalogue and custom)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, StringConstraints

from agentforge.models import SkillRecord, WorkflowEdge, WorkflowNode, WorkflowRecord
from agentforge.services import Services, get_services
from agentforge.skills_service import SkillInput
from agentforge.workflow_service import WorkflowInput

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


# -- workflows ------------------------------------------------------------------


class NodeIn(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    agent_id: str = Field(min_length=1, max_length=64)
    job: str = Field(default="", max_length=1000)
    x: float = Field(default=0, ge=-10_000, le=10_000)
    y: float = Field(default=0, ge=-10_000, le=10_000)


class EdgeIn(BaseModel):
    source: str = Field(min_length=1, max_length=40)
    target: str = Field(min_length=1, max_length=40)


class WorkflowIn(BaseModel):
    name: Name
    description: str = Field(default="", max_length=500)
    nodes: list[NodeIn] = Field(min_length=1, max_length=8)
    edges: list[EdgeIn] = Field(default_factory=list, max_length=32)
    delegation: bool = True

    def to_input(self) -> WorkflowInput:
        return WorkflowInput(
            self.name,
            self.description,
            [WorkflowNode(**node.model_dump()) for node in self.nodes],
            [WorkflowEdge(**edge.model_dump()) for edge in self.edges],
            self.delegation,
        )


class WorkflowOut(BaseModel):
    id: str
    name: str
    description: str
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]
    delegation: bool
    is_default: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, record: WorkflowRecord, default_id: str | None) -> WorkflowOut:
        return cls(**record.model_dump(), is_default=record.id == default_id)


@router.get("/api/v1/workflows", response_model=list[WorkflowOut])
async def list_workflows(services: ServicesDep) -> list[WorkflowOut]:
    default = await services.workflows.default_id()
    return [WorkflowOut.from_record(w, default) for w in await services.workflows.list()]


@router.post("/api/v1/workflows", response_model=WorkflowOut, status_code=201)
async def create_workflow(body: WorkflowIn, services: ServicesDep) -> WorkflowOut:
    record = await services.workflows.create(body.to_input())
    return WorkflowOut.from_record(record, await services.workflows.default_id())


@router.put("/api/v1/workflows/{workflow_id}", response_model=WorkflowOut)
async def update_workflow(workflow_id: str, body: WorkflowIn, services: ServicesDep) -> WorkflowOut:
    record = await services.workflows.update(workflow_id, body.to_input())
    return WorkflowOut.from_record(record, await services.workflows.default_id())


@router.post("/api/v1/workflows/{workflow_id}/default", response_model=WorkflowOut)
async def make_default_workflow(workflow_id: str, services: ServicesDep) -> WorkflowOut:
    await services.workflows.set_default(workflow_id)
    return WorkflowOut.from_record(await services.workflows.get(workflow_id), workflow_id)


@router.delete("/api/v1/workflows/{workflow_id}", status_code=204)
async def delete_workflow(workflow_id: str, services: ServicesDep) -> Response:
    await services.workflows.delete(workflow_id)
    return Response(status_code=204)


# -- skills ---------------------------------------------------------------------


class SkillIn(BaseModel):
    name: Name
    description: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=100_000)

    def to_input(self) -> SkillInput:
        return SkillInput(self.name, self.description.strip(), self.body)


class SkillOut(BaseModel):
    id: str
    name: str
    description: str
    body: str
    source: str
    source_url: str | None
    installed_at: datetime

    @classmethod
    def from_record(cls, record: SkillRecord) -> SkillOut:
        return cls(**record.model_dump())


class CatalogEntryOut(BaseModel):
    name: str
    url: str
    installed: bool


class CatalogOut(BaseModel):
    repo: str
    ref: str
    url: str
    skills: list[CatalogEntryOut]


class SkillPreviewOut(BaseModel):
    name: str
    description: str
    body: str
    url: str
    installed: bool


class InstallIn(BaseModel):
    name: str = Field(min_length=1, max_length=81)


@router.get("/api/v1/skills", response_model=list[SkillOut])
async def list_skills(services: ServicesDep) -> list[SkillOut]:
    return [SkillOut.from_record(s) for s in await services.skills.list()]


@router.post("/api/v1/skills", response_model=SkillOut, status_code=201)
async def create_skill(body: SkillIn, services: ServicesDep) -> SkillOut:
    return SkillOut.from_record(await services.skills.create(body.to_input()))


@router.put("/api/v1/skills/{skill_id}", response_model=SkillOut)
async def update_skill(skill_id: str, body: SkillIn, services: ServicesDep) -> SkillOut:
    return SkillOut.from_record(await services.skills.update(skill_id, body.to_input()))


@router.delete("/api/v1/skills/{skill_id}", status_code=204)
async def delete_skill(skill_id: str, services: ServicesDep) -> Response:
    await services.skills.delete(skill_id)
    return Response(status_code=204)


@router.get("/api/v1/skills/catalog", response_model=CatalogOut)
async def skill_catalog(
    services: ServicesDep, refresh: Annotated[bool, Query()] = False
) -> CatalogOut:
    installed = {s.id for s in await services.skills.list()}
    entries = await services.skills.catalog(refresh=refresh)
    return CatalogOut(
        **services.skills.source,
        skills=[
            CatalogEntryOut(name=e.name, url=e.url, installed=e.name in installed) for e in entries
        ],
    )


@router.get("/api/v1/skills/catalog/{name}", response_model=SkillPreviewOut)
async def preview_skill(name: str, services: ServicesDep) -> SkillPreviewOut:
    preview = await services.skills.preview(name)
    installed = {s.id for s in await services.skills.list()}
    return SkillPreviewOut(
        name=preview.name,
        description=preview.description,
        body=preview.body,
        url=preview.url,
        installed=preview.name in installed,
    )


@router.post("/api/v1/skills/install", response_model=SkillOut, status_code=201)
async def install_skill(body: InstallIn, services: ServicesDep) -> SkillOut:
    return SkillOut.from_record(await services.skills.install(body.name.strip()))
