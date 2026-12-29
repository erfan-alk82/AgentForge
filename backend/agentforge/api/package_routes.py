"""HTTP routes for agent packages: preview, install, evaluate, export, remove."""

from __future__ import annotations

from dataclasses import asdict, fields
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, model_validator

from agentforge import agent_evals
from agentforge.agents_service import AgentInput
from agentforge.api.schemas import AgentOut
from agentforge.api.workflow_routes import WorkflowOut
from agentforge.packages import MAX_BYTES, EvalCase
from agentforge.packages_export import ExportRequest
from agentforge.packages_service import InstallOptions, describe
from agentforge.services import Services, get_services
from agentforge.workflow_service import WorkflowInput

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


class PreviewIn(BaseModel):
    """Either a source to download from, or the package document itself."""

    source: str | None = Field(default=None, min_length=1, max_length=2000)
    document: str | None = Field(default=None, min_length=2, max_length=MAX_BYTES)

    @model_validator(mode="after")
    def _one(self) -> PreviewIn:
        if (self.source is None) == (self.document is None):
            raise ValueError("give either 'source' or 'document'")
        return self


class PreviewOut(BaseModel):
    package: dict[str, Any]
    # What this would change in the installed version; null when not installed.
    installed: dict[str, Any] | None = None
    # What the package needs that is not set up here.
    missing: list[dict[str, str]] = Field(default_factory=list)
    # Sent back unchanged to install exactly what was shown.
    document: str


class InstallIn(BaseModel):
    document: str = Field(min_length=2, max_length=MAX_BYTES)
    digest: str = Field(min_length=64, max_length=64)
    # The same digest again, to accept serious findings in the package's skills.
    acknowledged: str | None = Field(default=None, min_length=64, max_length=64)
    # Keys to take; omitted: everything. A chosen workflow brings its agents.
    agents: list[str] | None = Field(default=None, max_length=20)
    workflows: list[str] | None = Field(default=None, max_length=10)
    # keep, theirs or both, for items edited since the install.
    agent_choices: dict[str, str] = Field(default_factory=dict, max_length=20)
    workflow_choices: dict[str, str] = Field(default_factory=dict, max_length=10)
    models: dict[str, str] = Field(default_factory=dict, max_length=20)
    # Where it was downloaded from, so updates can be looked for on request.
    source: str = Field(default="", max_length=2000)


class UpdateOut(BaseModel):
    available: bool
    version: str
    source: str


class PreviousOut(BaseModel):
    document: str


class EvalIn(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)


class EvalOut(BaseModel):
    agent: str
    name: str
    passed: bool
    detail: str


class ExportIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    version: str = Field(default="1.0.0", max_length=40)
    description: str = Field(default="", max_length=500)
    author: str = Field(default="", max_length=200)
    license: str = Field(default="", max_length=100)
    changelog: str = Field(default="", max_length=4000)
    agent_ids: list[str] = Field(default_factory=list, max_length=20)
    workflow_ids: list[str] = Field(default_factory=list, max_length=10)
    # MCP servers to name as needed: their names and enabled tool names travel, nothing else.
    mcp_server_ids: list[str] = Field(default_factory=list, max_length=20)


class ExportWarning(BaseModel):
    where: str
    what: str


class ExportOut(BaseModel):
    document: str
    agents: list[str]
    workflows: list[str]
    skills: list[str]
    warnings: list[ExportWarning]


@router.get("/api/v1/packages")
async def list_packages(services: ServicesDep) -> list[dict[str, Any]]:
    return await services.packages.installed()


@router.get("/api/v1/packages/hub")
async def package_hub(services: ServicesDep) -> list[dict[str, str]]:
    return await services.packages.hub()


@router.post("/api/v1/packages/preview", response_model=PreviewOut)
async def preview_package(body: PreviewIn, services: ServicesDep) -> PreviewOut:
    document = body.document
    if document is None:
        assert body.source is not None
        document = await services.packages.fetch(body.source)
    opened = await services.packages.preview(document)
    return PreviewOut(
        package=describe(opened),
        installed=await services.packages.compare(opened),
        missing=await services.packages.missing(opened.manifest),
        document=document,
    )


@router.post("/api/v1/packages", status_code=201)
async def install_package(body: InstallIn, services: ServicesDep) -> dict[str, Any]:
    options = InstallOptions(**body.model_dump(exclude={"document", "digest", "acknowledged"}))
    return await services.packages.install(body.document, body.digest, body.acknowledged, options)


@router.get("/api/v1/packages/{name}/previous", response_model=PreviousOut)
async def previous_version(name: str, services: ServicesDep) -> PreviousOut:
    return PreviousOut(document=await services.packages.previous(name))


@router.post("/api/v1/packages/{name}/check-update", response_model=UpdateOut)
async def check_update(name: str, services: ServicesDep) -> UpdateOut:
    return UpdateOut(**await services.packages.check_update(name))


class AgentEvals(BaseModel):
    cases: list[EvalCase] = Field(default_factory=list, max_length=agent_evals.MAX_CASES)


@router.get("/api/v1/agents/{agent_id}/evals", response_model=AgentEvals)
async def get_agent_evals(agent_id: str, services: ServicesDep) -> AgentEvals:
    await services.agents.get(agent_id)
    return AgentEvals(cases=(await agent_evals.stored(services.storage)).get(agent_id, []))


@router.put("/api/v1/agents/{agent_id}/evals", response_model=AgentEvals)
async def set_agent_evals(agent_id: str, body: AgentEvals, services: ServicesDep) -> AgentEvals:
    await services.agents.get(agent_id)
    await agent_evals.save(services.storage, {agent_id: body.cases})
    return body


@router.post("/api/v1/agents/{agent_id}/evals/run", response_model=list[EvalOut])
async def run_agent_evals(agent_id: str, body: EvalIn, services: ServicesDep) -> list[EvalOut]:
    results = await agent_evals.evaluate_agent(
        services.storage, services.agents, services.providers, agent_id, body.provider_id
    )
    return [EvalOut(**vars(result)) for result in results]


@router.post("/api/v1/agents/{agent_id}/duplicate", response_model=AgentOut, status_code=201)
async def duplicate_agent(agent_id: str, services: ServicesDep) -> AgentOut:
    original = await services.agents.get(agent_id)
    copy = await services.agents.create(
        AgentInput(
            **{f.name: getattr(original, f.name) for f in fields(AgentInput) if f.name != "name"},
            name=f"{original.name[:53]} (copy)",
        )
    )
    cases = (await agent_evals.stored(services.storage)).get(agent_id, [])
    await agent_evals.save(services.storage, {copy.id: cases})
    return AgentOut.from_record(copy)


@router.post(
    "/api/v1/workflows/{workflow_id}/duplicate", response_model=WorkflowOut, status_code=201
)
async def duplicate_workflow(workflow_id: str, services: ServicesDep) -> WorkflowOut:
    original = await services.workflows.get(workflow_id)
    copy = await services.workflows.create(
        WorkflowInput(
            f"{original.name[:53]} (copy)",
            original.description,
            original.nodes,
            original.edges,
            original.delegation,
        )
    )
    return WorkflowOut.from_record(copy, await services.workflows.default_id())


@router.post("/api/v1/packages/export", response_model=ExportOut)
async def export_package(body: ExportIn, services: ServicesDep) -> ExportOut:
    exported = await services.packages.export(ExportRequest(**body.model_dump()))
    return ExportOut.model_validate(asdict(exported))


@router.post("/api/v1/packages/{name}/evals", response_model=list[EvalOut])
async def run_package_evals(name: str, body: EvalIn, services: ServicesDep) -> list[EvalOut]:
    results = await services.packages.evaluate(name, body.provider_id)
    return [EvalOut(**vars(result)) for result in results]


@router.delete("/api/v1/packages/{name}", status_code=204)
async def remove_package(name: str, services: ServicesDep) -> Response:
    await services.packages.remove(name)
    return Response(status_code=204)
