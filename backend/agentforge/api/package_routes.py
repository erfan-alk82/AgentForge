"""HTTP routes for agent packages: preview, install, evaluate, export, remove."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, model_validator

from agentforge.packages import MAX_BYTES
from agentforge.packages_export import ExportRequest
from agentforge.packages_service import describe
from agentforge.services import Services, get_services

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
    # Sent back unchanged to install exactly what was shown.
    document: str


class InstallIn(BaseModel):
    document: str = Field(min_length=2, max_length=MAX_BYTES)
    digest: str = Field(min_length=64, max_length=64)
    # The same digest again, to accept serious findings in the package's skills.
    acknowledged: str | None = Field(default=None, min_length=64, max_length=64)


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
    return PreviewOut(package=describe(opened), document=document)


@router.post("/api/v1/packages", status_code=201)
async def install_package(body: InstallIn, services: ServicesDep) -> dict[str, Any]:
    return await services.packages.install(body.document, body.digest, body.acknowledged)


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
