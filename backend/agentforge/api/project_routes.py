"""Projects, their members and the audit log."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from agentforge.api.auth_routes import caller
from agentforge.errors import AppError
from agentforge.identity import current_scope
from agentforge.models import (
    AskLevel,
    AuditEntry,
    CommandRule,
    MemberRecord,
    MergePolicy,
    ModelTier,
    PrGranularity,
    ProjectRecord,
    ProjectRole,
    TierName,
)
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    share_transcripts: bool | None = None
    # Sent as null to remove the product owner; left out to keep it.
    product_owner_agent_id: str | None = None
    po_instructions: str | None = Field(default=None, max_length=4000)
    po_model_tier: ModelTier | None = None
    po_ask_level: AskLevel | None = None
    # The whole tier -> provider map; a tier left out is no longer mapped.
    tier_providers: dict[TierName, str] | None = None
    # Shell commands every change has to pass; empty removes the check.
    test_command: str | None = Field(default=None, max_length=1000)
    lint_command: str | None = Field(default=None, max_length=1000)
    pr_granularity: PrGranularity | None = None
    ci_fix_attempts: int | None = Field(default=None, ge=0, le=5)
    # The whole list of rules for shell commands (ADR 0034).
    command_rules: list[CommandRule] | None = Field(default=None, max_length=100)
    merge_policy: MergePolicy | None = None
    # Extra path patterns that always wait for a person; the built-in ones can't be removed.
    protected_paths: list[Annotated[str, Field(min_length=1, max_length=200)]] | None = Field(
        default=None, max_length=50
    )


class ProjectOut(BaseModel):
    share_transcripts: bool
    product_owner_agent_id: str | None
    po_instructions: str
    po_model_tier: ModelTier
    po_ask_level: AskLevel
    tier_providers: dict[str, str]
    test_command: str
    lint_command: str
    pr_granularity: PrGranularity
    ci_fix_attempts: int
    command_rules: list[CommandRule]
    merge_policy: MergePolicy
    protected_paths: list[str]
    id: str
    name: str
    role: ProjectRole
    current: bool
    created_at: datetime


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: ProjectRole


def _project(record: ProjectRecord, role: str) -> ProjectOut:
    scope = current_scope.get()
    current = scope is not None and scope.project_id == record.id
    return ProjectOut(**record.model_dump(), role=role, current=current)


@router.get("/api/v1/projects", response_model=list[ProjectOut])
async def list_projects(services: ServicesDep) -> list[ProjectOut]:
    return [_project(p, role) for p, role in await services.projects.list_for(caller())]


@router.post("/api/v1/projects", response_model=ProjectOut, status_code=201)
async def create_project(body: ProjectIn, services: ServicesDep) -> ProjectOut:
    if not caller().is_admin:
        raise AppError("forbidden", "Only an administrator creates projects.", status_code=403)
    return _project(await services.projects.create(body.name), "owner")


@router.patch("/api/v1/projects/{project_id}", response_model=ProjectOut)
async def update_project(project_id: str, body: ProjectUpdate, services: ServicesDep) -> ProjectOut:
    project = await services.projects.require_role(caller(), project_id, "owner")
    if body.name is not None:
        project = await services.projects.rename(project_id, body.name)
    if body.share_transcripts is not None:
        project = await services.projects.set_share_transcripts(project_id, body.share_transcripts)
    owner_settings = {
        name: value
        for name, value in body.model_dump(exclude_unset=True).items()
        if name == "product_owner_agent_id" or (name.startswith("po_") and value is not None)
    }
    if owner_settings:
        project = await services.projects.set_product_owner(project_id, owner_settings)
    if body.tier_providers is not None:
        for provider_id in body.tier_providers.values():
            await services.providers.get(provider_id)
        project = await services.projects.set_tiers(project_id, dict(body.tier_providers))
    commands = body.model_dump(include={"test_command", "lint_command"}, exclude_none=True)
    if commands:
        project = await services.projects.set_checks(project_id, commands)
    if body.pr_granularity is not None:
        project = await services.projects.set_pr_granularity(project_id, body.pr_granularity)
    if body.ci_fix_attempts is not None:
        project = await services.projects.set_ci_fix_attempts(project_id, body.ci_fix_attempts)
    if body.command_rules is not None:
        project = await services.projects.set_command_rules(project_id, body.command_rules)
    merge = body.model_dump(include={"merge_policy", "protected_paths"}, exclude_none=True)
    if merge:
        project = await services.projects.set_merge_policy(project_id, merge)
    return _project(project, "owner")


@router.get("/api/v1/projects/{project_id}/members", response_model=list[MemberRecord])
async def list_members(project_id: str, services: ServicesDep) -> list[MemberRecord]:
    await services.projects.require_role(caller(), project_id, "viewer")
    return await services.projects.members(project_id)


@router.put("/api/v1/projects/{project_id}/members", response_model=list[MemberRecord])
async def set_member(project_id: str, body: MemberIn, services: ServicesDep) -> list[MemberRecord]:
    await services.projects.require_role(caller(), project_id, "owner")
    await services.projects.set_member(project_id, body.name, body.role)
    return await services.projects.members(project_id)


@router.delete("/api/v1/projects/{project_id}/members/{user_id}", status_code=204)
async def remove_member(project_id: str, user_id: str, services: ServicesDep) -> Response:
    await services.projects.require_role(caller(), project_id, "owner")
    await services.projects.remove_member(project_id, user_id)
    return Response(status_code=204)


# The export is a file for people, so it is capped rather than paged.
MAX_EXPORT = 10_000


def _audit_project() -> str | None:
    """An administrator sees everything, an owner their current project."""
    scope = current_scope.get()
    return None if caller().is_admin or scope is None else scope.project_id


@router.get("/api/v1/audit", response_model=list[AuditEntry])
async def audit_log(
    services: ServicesDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    actions_only: bool = False,
) -> list[AuditEntry]:
    """Who did what, newest first."""
    project = _audit_project()
    return await services.storage.list_audit(project, limit, actions_only=actions_only)


def _cell(value: object) -> object:
    """Keep a spreadsheet from reading a cell as a formula."""
    if isinstance(value, str) and value.lstrip()[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


@router.get("/api/v1/audit/export")
async def export_audit_log(
    services: ServicesDep, format: Literal["csv", "json"] = "csv"
) -> Response:
    entries = await services.storage.list_audit(_audit_project(), MAX_EXPORT)
    rows = [entry.model_dump(mode="json") for entry in entries]
    if format == "json":
        text, media = json.dumps(rows), "application/json"
    else:
        output = io.StringIO()
        writer = csv.writer(output)
        columns = list(AuditEntry.model_fields)
        writer.writerow(columns)
        writer.writerows([_cell(row[column]) for column in columns] for row in rows)
        text, media = output.getvalue(), "text/csv; charset=utf-8"
    headers = {"Content-Disposition": f'attachment; filename="agentforge-audit.{format}"'}
    return Response(text, media_type=media, headers=headers)
