"""Specifications: request, clarifying questions and answers."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from agentforge.api.auth_routes import caller
from agentforge.api.routes import start_run
from agentforge.api.schemas import RunCreate, RunOut
from agentforge.identity import project_for_new_rows
from agentforge.models import RunMode, SpecRecord
from agentforge.services import Services, get_services
from agentforge.specs import document

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
Answer = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class SpecCreate(BaseModel):
    request: Text
    provider_id: str = Field(min_length=1, max_length=64)
    workspace_id: str | None = Field(default=None, max_length=64)


class AnswersIn(BaseModel):
    answers: list[Answer] = Field(min_length=1, max_length=10)


class FeedbackIn(BaseModel):
    feedback: Text


class ContentIn(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)


class SendBackIn(BaseModel):
    reason: Text


class SpecOut(SpecRecord):
    content: str


def _out(spec: SpecRecord) -> SpecOut:
    return SpecOut(**spec.model_dump(), content=spec.body or document(spec))


@router.get("/api/v1/specs", response_model=list[SpecOut])
async def list_specs(services: ServicesDep) -> list[SpecOut]:
    return [_out(spec) for spec in await services.specs.list()]


@router.get("/api/v1/specs/{spec_id}", response_model=SpecOut)
async def get_spec(spec_id: str, services: ServicesDep) -> SpecOut:
    return _out(await services.specs.get(spec_id))


@router.post("/api/v1/specs", response_model=SpecOut, status_code=201)
async def create_spec(body: SpecCreate, services: ServicesDep) -> SpecOut:
    root, _ = await services.workspaces.resolve_for_run(body.workspace_id, None)
    await services.providers.get(body.provider_id)
    return _out(await services.specs.create(body.request, str(root), body.provider_id))


@router.post("/api/v1/specs/{spec_id}/answers", response_model=SpecOut)
async def answer_questions(spec_id: str, body: AnswersIn, services: ServicesDep) -> SpecOut:
    return _out(await services.specs.answer(spec_id, body.answers))


@router.post("/api/v1/specs/{spec_id}/prototype", response_model=SpecOut)
async def build_prototype(spec_id: str, services: ServicesDep) -> SpecOut:
    return _out(await services.specs.start_prototype(spec_id, services.runs))


@router.post("/api/v1/specs/{spec_id}/feedback", response_model=SpecOut)
async def prototype_feedback(spec_id: str, body: FeedbackIn, services: ServicesDep) -> SpecOut:
    return _out(await services.specs.finish_prototype(spec_id, body.feedback, services.runs))


@router.post("/api/v1/specs/{spec_id}/draft", response_model=SpecOut)
async def write_spec(spec_id: str, services: ServicesDep) -> SpecOut:
    return _out(await services.specs.write_draft(spec_id))


@router.put("/api/v1/specs/{spec_id}/content", response_model=SpecOut)
async def edit_spec(spec_id: str, body: ContentIn, services: ServicesDep) -> SpecOut:
    return _out(await services.specs.edit(spec_id, body.content))


async def _require_owner(services: Services) -> None:
    await services.projects.require_role(caller(), project_for_new_rows(), "owner")


@router.post("/api/v1/specs/{spec_id}/approve", response_model=SpecOut)
async def approve_spec(spec_id: str, services: ServicesDep) -> SpecOut:
    await _require_owner(services)
    spec = await services.specs.approve(spec_id)
    await services.tracker.plan(spec)
    return _out(spec)


@router.post("/api/v1/specs/{spec_id}/reject", response_model=SpecOut)
async def reject_spec(spec_id: str, body: SendBackIn, services: ServicesDep) -> SpecOut:
    await _require_owner(services)
    return _out(await services.specs.send_back(spec_id, body.reason))


@router.post("/api/v1/specs/{spec_id}/implement", response_model=RunOut, status_code=201)
async def implement_spec(spec_id: str, services: ServicesDep) -> RunOut:
    spec = await services.specs.require_approved(spec_id)
    task = f"Implement the approved specification in {spec.path}. Read it first and follow it."
    body = RunCreate(
        task=task, provider_id=spec.provider_id, workspace=spec.workspace, mode=RunMode.TEAM
    )
    return await start_run(body, services, spec=spec)
