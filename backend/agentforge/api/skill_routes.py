"""HTTP routes for skills: installed and custom skills, sources, catalogue, versions, publish."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, StringConstraints

from agentforge.models import SkillRecord, SkillSourceKind, SkillSourceRecord
from agentforge.services import Services, get_services
from agentforge.skill_publish import PublishTarget
from agentforge.skill_scan import Severity
from agentforge.skills_service import (
    ECC_SOURCE,
    CatalogSort,
    SkillInput,
    SourceInput,
    SourceStatus,
)

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
# The digest of reviewed content, sent to accept its serious scan findings.
Acknowledged = Annotated[str | None, Field(min_length=64, max_length=64)]
SourceId = Annotated[str, Query(min_length=1, max_length=64)]
Ref = Annotated[str | None, Query(min_length=1, max_length=100)]


class SkillIn(BaseModel):
    name: Name
    description: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=100_000)
    acknowledged: Acknowledged = None

    def to_input(self) -> SkillInput:
        return SkillInput(self.name, self.description.strip(), self.body)


class SkillOut(BaseModel):
    id: str
    name: str
    description: str
    body: str
    source: str
    source_url: str | None
    source_ref: str | None
    author: str | None
    license: str | None
    pinned: bool
    installed_at: datetime

    @classmethod
    def from_record(cls, record: SkillRecord) -> SkillOut:
        return cls(**record.model_dump())


class SourceIn(BaseModel):
    name: Name
    kind: SkillSourceKind
    location: str = Field(min_length=1, max_length=1000)
    ref: str = Field(default="main", max_length=100)
    path: str = Field(default="skills", max_length=200)

    def to_input(self) -> SourceInput:
        return SourceInput(self.name, self.kind, self.location, self.ref, self.path)


class SourceOut(BaseModel):
    id: str
    name: str
    kind: SkillSourceKind
    location: str
    ref: str
    path: str
    builtin: bool
    url: str
    # Filled in catalogue responses: how many skills it lists, or why it failed.
    count: int | None = None
    error: str | None = None

    @classmethod
    def of(
        cls, source: SkillSourceRecord, url: str, status: SourceStatus | None = None
    ) -> SourceOut:
        return cls(
            **source.model_dump(exclude={"created_at"}),
            url=url,
            count=status.count if status else None,
            error=status.error if status else None,
        )


class CatalogEntryOut(BaseModel):
    source: str
    name: str
    url: str
    description: str
    author: str | None
    license: str | None
    tags: list[str]
    updated_at: str | None
    popularity: int | None
    installed: bool


class CatalogOut(BaseModel):
    # The built-in ECC source (kept for older clients).
    repo: str
    ref: str
    url: str
    sources: list[SourceOut]
    skills: list[CatalogEntryOut]


class FindingOut(BaseModel):
    severity: Severity
    reason: str
    excerpt: str


class AckIn(BaseModel):
    acknowledged: Acknowledged = None


class SkillPreviewOut(BaseModel):
    source: str
    name: str
    description: str
    body: str
    url: str
    ref: str | None
    author: str | None
    license: str | None
    tags: list[str]
    warnings: list[str]
    findings: list[FindingOut]
    digest: str
    needs_acknowledgement: bool
    installed: bool


class InstallIn(BaseModel):
    name: str = Field(min_length=1, max_length=81)
    source: str = Field(default=ECC_SOURCE, min_length=1, max_length=64)
    # A tag or commit to pin to (GitHub sources); omitted = the source's branch, unpinned.
    ref: str | None = Field(default=None, min_length=1, max_length=100)
    acknowledged: Acknowledged = None


class SkillVersionOut(BaseModel):
    id: int
    saved_at: str
    source: str
    source_ref: str | None
    description: str
    body: str


class RollbackIn(BaseModel):
    version_id: int
    acknowledged: Acknowledged = None


class PublishIn(BaseModel):
    repo: str = Field(min_length=3, max_length=200)
    branch: str = Field(default="main", max_length=100)
    path: str = Field(default="skills", max_length=200)
    message: str = Field(default="", max_length=200)


class PublishOut(BaseModel):
    url: str
    commit: str | None
    created: bool


class SkillUpdateOut(BaseModel):
    skill_id: str
    source: str
    current_ref: str | None
    latest_ref: str | None


# -- installed and custom skills --------------------------------------------------


@router.get("/api/v1/skills", response_model=list[SkillOut])
async def list_skills(services: ServicesDep) -> list[SkillOut]:
    return [SkillOut.from_record(s) for s in await services.skills.list()]


@router.post("/api/v1/skills", response_model=SkillOut, status_code=201)
async def create_skill(body: SkillIn, services: ServicesDep) -> SkillOut:
    return SkillOut.from_record(await services.skills.create(body.to_input(), body.acknowledged))


@router.put("/api/v1/skills/{skill_id}", response_model=SkillOut)
async def update_skill(skill_id: str, body: SkillIn, services: ServicesDep) -> SkillOut:
    skill = await services.skills.update(skill_id, body.to_input(), body.acknowledged)
    return SkillOut.from_record(skill)


@router.delete("/api/v1/skills/{skill_id}", status_code=204)
async def delete_skill(skill_id: str, services: ServicesDep) -> Response:
    await services.skills.delete(skill_id)
    return Response(status_code=204)


# -- sources ------------------------------------------------------------------------


@router.get("/api/v1/skills/sources", response_model=list[SourceOut])
async def list_sources(services: ServicesDep) -> list[SourceOut]:
    skills = services.skills
    return [SourceOut.of(s, skills.source_url(s)) for s in await skills.sources()]


@router.post("/api/v1/skills/sources", response_model=SourceOut, status_code=201)
async def add_source(body: SourceIn, services: ServicesDep) -> SourceOut:
    source = await services.skills.add_source(body.to_input())
    return SourceOut.of(source, services.skills.source_url(source))


@router.delete("/api/v1/skills/sources/{source_id}", status_code=204)
async def remove_source(source_id: str, services: ServicesDep) -> Response:
    await services.skills.remove_source(source_id)
    return Response(status_code=204)


# -- catalogue, install and updates ---------------------------------------------------


@router.get("/api/v1/skills/catalog", response_model=CatalogOut)
async def skill_catalog(
    services: ServicesDep,
    refresh: Annotated[bool, Query()] = False,
    q: Annotated[str, Query(max_length=200)] = "",
    source: Annotated[str | None, Query(max_length=64)] = None,
    tag: Annotated[str, Query(max_length=30)] = "",
    sort: Annotated[CatalogSort, Query()] = "name",
) -> CatalogOut:
    installed = {(s.source, s.id) for s in await services.skills.list()}
    statuses, entries = await services.skills.catalog(
        source_id=source, query=q, tag=tag, sort=sort, refresh=refresh
    )
    return CatalogOut(
        **services.skills.source,
        sources=[SourceOut.of(s.source, s.url, s) for s in statuses],
        skills=[
            CatalogEntryOut(
                source=e.source,
                name=e.name,
                url=e.url,
                description=e.description,
                author=e.author,
                license=e.license,
                tags=list(e.tags),
                updated_at=e.updated_at,
                popularity=e.popularity,
                installed=(e.source, e.name) in installed,
            )
            for e in entries
        ],
    )


@router.get("/api/v1/skills/catalog/{name}", response_model=SkillPreviewOut)
async def preview_skill(
    name: str, services: ServicesDep, source: SourceId = ECC_SOURCE, ref: Ref = None
) -> SkillPreviewOut:
    preview = await services.skills.preview(name, source, ref)
    installed = {(s.source, s.id) for s in await services.skills.list()}
    return SkillPreviewOut(
        source=preview.source,
        name=preview.name,
        description=preview.description,
        body=preview.body,
        url=preview.url,
        ref=preview.ref,
        author=preview.author,
        license=preview.license,
        tags=list(preview.tags),
        warnings=list(preview.warnings),
        findings=[FindingOut(**vars(f)) for f in preview.findings],
        digest=preview.digest,
        needs_acknowledgement=preview.needs_acknowledgement,
        installed=(preview.source, preview.name) in installed,
    )


@router.post("/api/v1/skills/install", response_model=SkillOut, status_code=201)
async def install_skill(body: InstallIn, services: ServicesDep) -> SkillOut:
    skill = await services.skills.install(
        body.name.strip(), body.source, body.ref, body.acknowledged
    )
    return SkillOut.from_record(skill)


@router.get("/api/v1/skills/updates", response_model=list[SkillUpdateOut])
async def skill_updates(services: ServicesDep) -> list[SkillUpdateOut]:
    return [SkillUpdateOut(**vars(u)) for u in await services.skills.updates()]


@router.post("/api/v1/skills/{skill_id}/update", response_model=SkillOut)
async def update_from_source(
    skill_id: str, services: ServicesDep, body: AckIn | None = None
) -> SkillOut:
    skill = await services.skills.update_skill(skill_id, body.acknowledged if body else None)
    return SkillOut.from_record(skill)


# -- versions and publishing ------------------------------------------------------------


@router.get("/api/v1/skills/{skill_id}/versions", response_model=list[SkillVersionOut])
async def skill_versions(skill_id: str, services: ServicesDep) -> list[SkillVersionOut]:
    return [
        SkillVersionOut(
            id=v.id,
            saved_at=v.saved_at,
            source=v.skill.source,
            source_ref=v.skill.source_ref,
            description=v.skill.description,
            body=v.skill.body,
        )
        for v in await services.skills.versions(skill_id)
    ]


@router.post("/api/v1/skills/{skill_id}/rollback", response_model=SkillOut)
async def rollback_skill(skill_id: str, body: RollbackIn, services: ServicesDep) -> SkillOut:
    skill = await services.skills.rollback(skill_id, body.version_id, body.acknowledged)
    return SkillOut.from_record(skill)


@router.post("/api/v1/skills/{skill_id}/publish", response_model=PublishOut)
async def publish_skill(skill_id: str, body: PublishIn, services: ServicesDep) -> PublishOut:
    target = PublishTarget(body.repo, body.branch, body.path, body.message)
    return PublishOut(**vars(await services.skills.publish(skill_id, target)))
