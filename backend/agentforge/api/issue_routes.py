"""HTTP routes for the issues of a project's connected repositories (#204)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from agentforge.issues import AttachedIssue, IssueDetail, IssuePage
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
Filter = Annotated[str, Query(max_length=200)]
RepoPath = "/api/v1/repos/{owner}/{name}/issues"


@router.get(RepoPath, response_model=IssuePage)
async def list_issues(
    owner: str,
    name: str,
    services: ServicesDep,
    q: Filter = "",
    state: Literal["open", "closed", "all"] = "open",
    label: Filter = "",
    milestone: Filter = "",
    assignee: Filter = "",
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
) -> IssuePage:
    return await services.issues.browse(
        f"{owner}/{name}",
        query=q,
        state=state,
        label=label,
        milestone=milestone,
        assignee=assignee,
        page=page,
    )


@router.get(RepoPath + "/{number}", response_model=IssueDetail)
async def get_issue(owner: str, name: str, number: int, services: ServicesDep) -> IssueDetail:
    return await services.issues.get(f"{owner}/{name}", number)


@router.get("/api/v1/runs/{run_id}/issues", response_model=list[AttachedIssue])
async def run_issues(run_id: str, services: ServicesDep) -> list[AttachedIssue]:
    """The issues a task was given, as it saw them."""
    await services.runs.get(run_id)  # only a task of this project
    return await services.issues.of_run(run_id)
