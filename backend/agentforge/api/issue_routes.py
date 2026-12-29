"""HTTP routes for the issues of a project's connected repositories (#204)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from agentforge import finish, reviews
from agentforge.api.routes import start_run
from agentforge.api.schemas import RunCreate, RunOut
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


class FinishIn(BaseModel):
    close: bool = True
    message: str = Field(default="", max_length=2000)
    push: bool = True
    open_pull: bool = True
    comment: str = Field(default="", max_length=4000)
    replies: dict[int, str] = Field(default_factory=dict, max_length=50)

    def options(self) -> finish.Options:
        replies = tuple(sorted((k, v[:4000]) for k, v in self.replies.items()))
        return finish.Options(
            self.close, self.message, self.push, self.open_pull, self.comment, replies
        )


class FinishApply(FinishIn):
    digest: str = Field(min_length=64, max_length=64)


class PlanOut(BaseModel):
    repo: str
    head: str
    base: str
    message: str
    files: list[str]
    commits: list[str]
    file_count: int
    commit_count: int | None
    title: str
    body: str
    draft: bool
    labels: list[str]
    reviewers: list[str]
    assignees: list[str]
    comment: str
    replies: list[tuple[int, str]]
    note: str
    push: bool
    open_pull: bool
    digest: str


class OutcomeOut(BaseModel):
    branch: str
    committed: bool
    pushed: bool
    url: str | None


@router.post("/api/v1/runs/{run_id}/finish/preview", response_model=PlanOut)
async def preview_finish(run_id: str, body: FinishIn, services: ServicesDep) -> PlanOut:
    plan = await finish.preview(services, run_id, body.options())
    return PlanOut.model_validate({**plan.__dict__, "digest": plan.digest})


@router.post("/api/v1/runs/{run_id}/finish", response_model=OutcomeOut)
async def apply_finish(run_id: str, body: FinishApply, services: ServicesDep) -> OutcomeOut:
    """Commit, push and open the pull request exactly as previewed."""
    done = await finish.apply(services, run_id, body.options(), body.digest)
    return OutcomeOut.model_validate(done.__dict__)


@router.get("/api/v1/runs/{run_id}/finish", response_model=OutcomeOut | None)
async def finish_state(run_id: str, services: ServicesDep) -> OutcomeOut | None:
    await services.runs.get(run_id)  # only a task of this project
    done = await finish.state_of(services, run_id)
    return OutcomeOut.model_validate(done.__dict__) if done else None


class FollowUpIn(BaseModel):
    threads: list[int] = Field(min_length=1, max_length=50)
    instructions: str = Field(default="", max_length=2000)


@router.get("/api/v1/runs/{run_id}/review", response_model=reviews.PullReview)
async def pull_review(run_id: str, services: ServicesDep) -> reviews.PullReview:
    return await reviews.read(services, run_id)


@router.post("/api/v1/runs/{run_id}/review/follow-up", response_model=RunOut, status_code=201)
async def address_comments(run_id: str, body: FollowUpIn, services: ServicesDep) -> RunOut:
    """A task on the same branch, with the same permissions, for the chosen comment threads."""
    task, context = await reviews.follow_up(services, run_id, body.threads, body.instructions)
    parent = await services.runs.get(run_id)
    attached = await services.issues.of_run(run_id)
    request = RunCreate(
        task=task,
        provider_id=parent.provider_id,
        mode=parent.mode,
        parent_run_id=run_id,
        permissions=parent.permissions,
        issues=[{"repo": a.repo, "number": a.number} for a in attached],
    )
    return await start_run(request, services, extra_context=context)
