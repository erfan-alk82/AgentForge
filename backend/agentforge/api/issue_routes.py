"""HTTP routes for the issues of a project's connected repositories (#204)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from agentforge import after_pull, branch_update, finish, issue_work, pr_review, reviews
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


class WorkRun(BaseModel):
    id: str
    status: str
    task: str


class WorkTask(BaseModel):
    id: str
    title: str
    status: str
    run_id: str | None


class WorkSpec(BaseModel):
    id: str
    title: str
    status: str


class IssueWork(BaseModel):
    suggestion: Literal["quick", "planned"]
    reason: str
    tasks: list[WorkTask]
    runs: list[WorkRun]
    specs: list[WorkSpec]


class BoardIn(BaseModel):
    numbers: list[int] = Field(min_length=1, max_length=issue_work.MAX_BOARD_ISSUES)
    provider_id: str = Field(min_length=1, max_length=64)


class PlanIn(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)


class PlannedOut(BaseModel):
    spec_id: str


@router.get(RepoPath + "/{number}/work", response_model=IssueWork)
async def issue_tasks(owner: str, name: str, number: int, services: ServicesDep) -> IssueWork:
    """What already belongs to an issue, and how big it looks."""
    issue = await services.issues.get(f"{owner}/{name}", number)
    found = await issue_work.belonging(services, issue.repo, number)
    suggestion, reason = issue_work.suggest(issue)
    return IssueWork(
        suggestion=suggestion,
        reason=reason,
        tasks=[
            WorkTask(**t.model_dump(include=set(WorkTask.model_fields))) for t in found["tasks"]
        ],
        runs=[WorkRun(id=r.id, status=r.status.value, task=r.task) for r in found["runs"]],
        specs=[WorkSpec(id=s.id, title=s.title, status=s.status) for s in found["specs"]],
    )


@router.post(RepoPath + "/board", response_model=list[WorkTask], status_code=201)
async def add_to_board(
    owner: str, name: str, body: BoardIn, services: ServicesDep
) -> list[WorkTask]:
    """A task without a specification for each issue, blockers first. Starts nothing."""
    tasks = await issue_work.add_to_board(
        services, f"{owner}/{name}", body.numbers, body.provider_id
    )
    return [WorkTask(**t.model_dump(include=set(WorkTask.model_fields))) for t in tasks]


@router.post(RepoPath + "/{number}/plan", response_model=PlannedOut, status_code=201)
async def plan_issue(
    owner: str, name: str, number: int, body: PlanIn, services: ServicesDep
) -> PlannedOut:
    """Hand the issue to the product owner, who asks and writes a specification."""
    spec = await issue_work.plan(services, f"{owner}/{name}", number, body.provider_id)
    return PlannedOut(spec_id=spec.id)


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
    per_step: bool = False

    def options(self) -> finish.Options:
        replies = tuple(sorted((k, v[:4000]) for k, v in self.replies.items()))
        return finish.Options(
            self.close,
            self.message,
            self.push,
            self.open_pull,
            self.comment,
            replies,
            self.per_step,
        )


class FinishApply(FinishIn):
    digest: str = Field(min_length=64, max_length=64)


class PlanOut(BaseModel):
    repo: str
    steps: list[tuple[str, str, list[str]]] = Field(default_factory=list)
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


class ClaimApply(after_pull.Claim):
    digest: str = Field(min_length=64, max_length=64)


@router.post("/api/v1/repos/{owner}/{name}/issues/{number}/claim/preview")
async def preview_claim(
    owner: str, name: str, number: int, body: after_pull.Claim, services: ServicesDep
) -> dict[str, object]:
    """What "work started" would send to the issue. Nothing is sent."""
    plan = await after_pull.preview_claim(services, f"{owner}/{name}", number, body)
    return {**plan.model_dump(), "digest": plan.digest}


@router.post("/api/v1/repos/{owner}/{name}/issues/{number}/claim")
async def claim_issue(
    owner: str, name: str, number: int, body: ClaimApply, services: ServicesDep
) -> after_pull.ClaimPlan:
    chosen = after_pull.Claim(comment=body.comment, assign=body.assign, label=body.label)
    repo = f"{owner}/{name}"
    return await after_pull.claim(services, repo, number, chosen, body.digest)


@router.get("/api/v1/runs/{run_id}/finish/status")
async def pull_status(run_id: str, services: ServicesDep) -> after_pull.PullStatus:
    return await after_pull.status(services, run_id)


@router.post("/api/v1/runs/{run_id}/finish/cleanup", status_code=204)
async def clean_up(run_id: str, services: ServicesDep) -> None:
    await after_pull.clean_up(services, run_id)


class UpdateOut(BaseModel):
    branch: str
    base: str
    behind: int
    unpushed: int
    conflicts: bool
    merging: bool
    digest: str

    @classmethod
    def of(cls, update: branch_update.Update) -> UpdateOut:
        return cls.model_validate({**update.__dict__, "digest": update.digest})


class DigestIn(BaseModel):
    digest: str = Field(min_length=64, max_length=64)


@router.post("/api/v1/runs/{run_id}/review/update-branch/preview")
async def preview_update(run_id: str, services: ServicesDep) -> UpdateOut:
    return UpdateOut.of(await branch_update.preview(services, run_id))


@router.post("/api/v1/runs/{run_id}/review/update-branch", status_code=204)
async def update_branch(run_id: str, body: DigestIn, services: ServicesDep) -> None:
    """Merge the base into the branch and push; never a force-push."""
    await branch_update.apply(services, run_id, body.digest)


@router.post(
    "/api/v1/runs/{run_id}/review/update-branch/resolve", response_model=RunOut, status_code=201
)
async def resolve_conflicts(run_id: str, body: DigestIn, services: ServicesDep) -> RunOut:
    task = await branch_update.start_conflicts(services, run_id, body.digest)
    try:
        return await _continue(services, run_id, task, None)
    except Exception:
        await branch_update.abort(services, run_id)  # no task, so no half merge either
        raise


@router.post("/api/v1/runs/{run_id}/review/update-branch/abort", status_code=204)
async def abort_update(run_id: str, services: ServicesDep) -> None:
    await branch_update.abort(services, run_id)


@router.get("/api/v1/runs/{run_id}/review/drafts")
async def reply_drafts(run_id: str, services: ServicesDep) -> dict[int, str]:
    return await reviews.drafts(services, run_id)


class ReviewDraftIn(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)


class ReviewPostIn(BaseModel):
    sha: str = Field(min_length=4, max_length=64)
    body: str = Field(min_length=1, max_length=pr_review.MAX_BODY)


class ReviewPostOut(BaseModel):
    url: str


@router.post("/api/v1/repos/{owner}/{name}/pulls/{number}/review/draft")
async def draft_review(
    owner: str, name: str, number: int, body: ReviewDraftIn, services: ServicesDep
) -> pr_review.Draft:
    """A reviewer reads the changes as text. Nothing is run and nothing is sent."""
    return await pr_review.draft(services, f"{owner}/{name}", number, body.provider_id)


@router.post("/api/v1/repos/{owner}/{name}/pulls/{number}/review")
async def post_review(
    owner: str, name: str, number: int, body: ReviewPostIn, services: ServicesDep
) -> ReviewPostOut:
    url = await pr_review.post(services, f"{owner}/{name}", number, body.sha, body.body)
    return ReviewPostOut(url=url)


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
    return await _continue(services, run_id, task, context)


async def _continue(services: Services, run_id: str, task: str, context: str | None) -> RunOut:
    """A follow-up with the permissions, issues and branch of the task it continues."""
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
