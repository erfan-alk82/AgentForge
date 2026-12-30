"""HTTP routes for workspace details: overview, files, preview, search and clone."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from agentforge import projectmem
from agentforge.api.schemas import RunOut, WorkspaceName, WorkspaceOut
from agentforge.errors import AppError
from agentforge.github_service import GitHubError, check_repo
from agentforge.services import Services, get_services
from agentforge.skill_suggestions import dismiss_suggestion, suggest_skills

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
RelPath = Annotated[str, Query(max_length=1000)]
RECENT_RUNS = 10


class ExtensionOut(BaseModel):
    extension: str
    files: int
    bytes: int


class StatsOut(BaseModel):
    files: int
    dirs: int
    bytes: int
    extensions: list[ExtensionOut]
    truncated: bool
    engine: str


class GitOut(BaseModel):
    branch: str | None
    changed_files: int
    last_commit: dict[str, str] | None
    remote: str | None
    repository_root: str | None


class OverviewOut(BaseModel):
    exists: bool
    stats: StatsOut | None
    git: GitOut | None
    run_count: int
    last_run_at: str | None
    recent_runs: list[RunOut]


class FileEntryOut(BaseModel):
    name: str
    path: str
    kind: str
    size: int | None
    modified: str | None


class FileListOut(BaseModel):
    path: str
    entries: list[FileEntryOut]
    truncated: bool


class FilePreviewOut(BaseModel):
    path: str
    size: int
    text: str | None
    truncated: bool
    binary: bool


class FoundOut(BaseModel):
    paths: list[str]
    truncated: bool
    engine: str


class ProjectMemoryOut(BaseModel):
    available: bool = Field(description="projectmem is installed in the backend.")
    initialized: bool = Field(description="The workspace has a .projectmem folder.")
    summary: str | None = Field(description="Contents of .projectmem/summary.md, if any.")


class SuggestionOut(BaseModel):
    source: str
    name: str
    description: str
    reason: str = Field(description="What in the workspace made this skill fit.")


class DismissIn(BaseModel):
    source: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=81)


class CloneIn(BaseModel):
    repo: str = Field(min_length=3, max_length=140, description="owner/name on GitHub")
    parent: str = Field(min_length=1, max_length=1000, description="Folder to clone into")
    folder: str = Field(default="", max_length=100, description="New folder name; repo name")
    name: WorkspaceName | None = None


async def _root(services: Services, workspace_id: str):  # type: ignore[no-untyped-def]
    record = await services.workspaces.get(workspace_id)
    return await services.workspaces.resolve_path(record.path), record


@router.get("/api/v1/workspaces/{workspace_id}/overview", response_model=OverviewOut)
async def workspace_overview(workspace_id: str, services: ServicesDep) -> OverviewOut:
    record = await services.workspaces.get(workspace_id)
    counts = await services.storage.runs_by_workspace()
    count, last = counts.get(record.path, (0, None))
    recent = await services.storage.list_runs_in_workspace(record.path, RECENT_RUNS)
    try:
        root = await services.workspaces.resolve_path(record.path)
    except AppError:
        return OverviewOut(
            exists=False,
            stats=None,
            git=None,
            run_count=count,
            last_run_at=last,
            recent_runs=[RunOut.from_record(r) for r in recent],
        )
    # Independent and both disk-bound: scan and ask git at the same time.
    stats, git = await asyncio.gather(services.insights.stats(root), services.insights.git(root))
    return OverviewOut(
        exists=True,
        stats=StatsOut(
            files=stats.files,
            dirs=stats.dirs,
            bytes=stats.bytes,
            extensions=[ExtensionOut(**vars(e)) for e in stats.extensions],
            truncated=stats.truncated,
            engine=stats.engine,
        ),
        git=GitOut(**vars(git)) if git else None,
        run_count=count,
        last_run_at=last,
        recent_runs=[RunOut.from_record(r) for r in recent],
    )


@router.get("/api/v1/workspaces/{workspace_id}/files", response_model=FileListOut)
async def workspace_files(
    workspace_id: str, services: ServicesDep, path: RelPath = ""
) -> FileListOut:
    root, _ = await _root(services, workspace_id)
    entries, truncated = await services.insights.list_files(root, path)
    return FileListOut(
        path=path.strip("/"),
        entries=[FileEntryOut(**vars(e)) for e in entries],
        truncated=truncated,
    )


@router.get("/api/v1/workspaces/{workspace_id}/file", response_model=FilePreviewOut)
async def workspace_file(workspace_id: str, path: RelPath, services: ServicesDep) -> FilePreviewOut:
    root, _ = await _root(services, workspace_id)
    return FilePreviewOut(**vars(await services.insights.preview(root, path)))


@router.get("/api/v1/workspaces/{workspace_id}/find", response_model=FoundOut)
async def workspace_find(
    workspace_id: str,
    services: ServicesDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
) -> FoundOut:
    root, _ = await _root(services, workspace_id)
    found = await services.insights.find(root, q)
    return FoundOut(paths=list(found.paths), truncated=found.truncated, engine=found.engine)


@router.get("/api/v1/workspaces/{workspace_id}/projectmem", response_model=ProjectMemoryOut)
async def workspace_project_memory(workspace_id: str, services: ServicesDep) -> ProjectMemoryOut:
    root, _ = await _root(services, workspace_id)
    return ProjectMemoryOut(**vars(await projectmem.workspace_status(root)))


@router.post("/api/v1/workspaces/{workspace_id}/projectmem", response_model=ProjectMemoryOut)
async def init_project_memory(workspace_id: str, services: ServicesDep) -> ProjectMemoryOut:
    root, _ = await _root(services, workspace_id)
    return ProjectMemoryOut(**vars(await projectmem.initialize(root)))


@router.get(
    "/api/v1/workspaces/{workspace_id}/skill-suggestions", response_model=list[SuggestionOut]
)
async def skill_suggestions(workspace_id: str, services: ServicesDep) -> list[SuggestionOut]:
    record = await services.workspaces.get(workspace_id)
    try:
        root = await services.workspaces.resolve_path(record.path)
    except AppError:
        return []  # the folder is gone or no longer allowed; the overview says so
    found = await suggest_skills(services.storage, services.skills, record.id, root)
    return [SuggestionOut(**vars(s)) for s in found]


@router.post("/api/v1/workspaces/{workspace_id}/skill-suggestions/dismiss", status_code=204)
async def dismiss_skill_suggestion(
    workspace_id: str, body: DismissIn, services: ServicesDep
) -> Response:
    record = await services.workspaces.get(workspace_id)
    await dismiss_suggestion(services.storage, record.id, body.source, body.name)
    return Response(status_code=204)


@router.post("/api/v1/workspaces/clone", response_model=WorkspaceOut, status_code=201)
async def clone_workspace(body: CloneIn, services: ServicesDep) -> WorkspaceOut:
    web = services.github.web_url
    repo = body.repo.strip().removeprefix(f"{web}/").removesuffix(".git").strip("/")
    try:
        check_repo(repo)
    except GitHubError as exc:
        raise AppError("invalid_repo", str(exc)) from exc
    client = await services.github.client()
    folder = body.folder.strip() or repo.split("/")[1]
    try:
        env = client.git_env(repo) if client else None
    except GitHubError as exc:
        raise AppError("github_auth", str(exc)) from exc
    record = await services.workspaces.clone(
        repo,
        body.parent,
        folder,
        body.name or folder,
        env,
        web,
    )
    default = (await services.workspaces.default()).path
    return WorkspaceOut.from_record(record, default)
