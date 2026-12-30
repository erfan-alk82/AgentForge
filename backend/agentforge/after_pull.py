"""What happens around a task's pull request (ADR 0054): saying work started, how the
pull request stands, and cleaning up once it is merged."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field

from agentforge import (
    finish,
    identity,
    label_start,
    pr_body,
    pr_checks,
    pull_requests,
    repos,
    task_worktrees,
)
from agentforge.errors import AppError, ConflictError
from agentforge.github_service import GitHubError

if TYPE_CHECKING:
    from agentforge.services import Services

DEFAULT_COMMENT = "Working on this with AgentForge."


class Claim(BaseModel):
    """What to say and set on an issue when work starts. All off unless chosen."""

    comment: str = Field(default="", max_length=4000)
    assign: bool = False
    label: str = Field(default="", max_length=50)


class ClaimPlan(Claim):
    repo: str
    number: int
    assignee: str = ""

    @property
    def digest(self) -> str:
        data = json.dumps(self.model_dump(), sort_keys=True)
        return hashlib.sha256(data.encode()).hexdigest()


async def preview_claim(services: Services, repo: str, number: int, claim: Claim) -> ClaimPlan:
    connected = await repos.load(services.storage)
    link = connected.find(repo)
    rules = connected.effective(repo)
    if link is None or rules is None:
        raise ConflictError("repo_not_connected", "Connect this repository to the project.")
    client = await finish.signed_in(services)
    redact = await pull_requests.redactor(services, client, link.workspace or "")
    comment = pr_body.defuse(redact(claim.comment.strip()))
    label = claim.label.strip()
    if comment and rules.mode("comment") == "off":
        raise ConflictError("comment_off", "This project turns comments off for it.")
    if (claim.assign or label) and rules.mode("open_issues") == "off":
        raise ConflictError("issues_off", "This project turns changes to issues off for it.")
    if not (comment or claim.assign or label):
        raise ConflictError("nothing_to_send", "Choose something to send.")
    if label and label.lower() == await label_start.trigger(services, link.repo):
        raise ConflictError("trigger_label", "That label starts tasks here; choose another one.")
    login = ""
    if claim.assign:
        login = str((await services.github.status())["login"] or "")
    return ClaimPlan(
        repo=link.repo,
        number=number,
        comment=comment,
        assign=claim.assign,
        label=label,
        assignee=login,
    )


async def claim(
    services: Services, repo: str, number: int, chosen: Claim, digest: str
) -> ClaimPlan:
    async with pull_requests.lock(f"claim:{repo.lower()}#{number}"):
        plan = await preview_claim(services, repo, number, chosen)
        if plan.digest != digest:
            raise ConflictError("preview_stale", "Something changed since you read it. Look again.")
        client = await finish.signed_in(services)
        path = f"/repos/{plan.repo}/issues/{number}"
        # Adding an assignee or a label twice changes nothing; the comment carries a mark.
        if plan.assignee:
            body = {"assignees": [plan.assignee]}
            await finish.send(client, "POST", f"{path}/assignees", json=body)
        if plan.label:
            await finish.send(client, "POST", f"{path}/labels", json={"labels": [plan.label]})
        if plan.comment:
            mark = f"start:{identity.project_for_new_rows()}"
            await finish.comment_once(client, plan.repo, number, mark, plan.comment)
        return plan


class PullStatus(BaseModel):
    url: str
    state: Literal["open", "merged", "closed"]
    checks: pr_checks.Outcome
    review: Literal["approved", "changes_requested", "none"]
    issue_state: str


async def _published(services: Services, run_id: str) -> tuple[Any, ...]:
    run = await services.runs.get(run_id)
    done = await finish.state_of(services, run_id)
    attached = await services.issues.of_run(run_id)
    if done is None or done.number is None or not attached:
        raise ConflictError("no_pull", "This task has not opened a pull request.")
    repo = attached[0].repo
    rules = (await repos.load(services.storage, run.project_id)).effective(repo)
    if rules is None or rules.mode("read") == "off":
        raise ConflictError("repo_not_connected", "That repository is no longer connected.")
    client = await finish.signed_in(services)
    pull = await finish.send(client, "GET", f"/repos/{repo}/pulls/{done.number}")
    return run, done, attached[0], client, pull


def _review(reviews: list[dict[str, Any]]) -> Literal["approved", "changes_requested", "none"]:
    latest: dict[str, str] = {}
    for review in reviews:
        if review.get("state") in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            latest[str((review.get("user") or {}).get("login"))] = review["state"]
    if "CHANGES_REQUESTED" in latest.values():
        return "changes_requested"
    return "approved" if "APPROVED" in latest.values() else "none"


async def status(services: Services, run_id: str) -> PullStatus:
    _, done, issue, client, pull = await _published(services, run_id)
    base = f"/repos/{issue.repo}"
    try:
        checks = await pr_checks.read_checks(client, issue.repo, pull["head"]["sha"])
    except GitHubError as exc:
        raise AppError("github_error", str(exc), status_code=502) from exc
    reviews = await finish.send(
        client, "GET", f"{base}/pulls/{done.number}/reviews", params={"per_page": 100}
    )
    found = await finish.send(client, "GET", f"{base}/issues/{issue.number}")
    return PullStatus(
        url=done.url or "",
        state="merged" if pull.get("merged") else pull["state"],
        checks=checks.outcome,
        review=_review(reviews),
        issue_state=str(found.get("state", "")),
    )


async def clean_up(services: Services, run_id: str) -> None:
    """Delete the merged branch and its worktree. The branch on GitHub is left alone."""
    async with pull_requests.lock(f"finish:{run_id}"):
        run, done, _, _, pull = await _published(services, run_id)
        if not pull.get("merged"):
            raise ConflictError("not_merged", "The pull request is not merged.")
        home = await services.workspaces.resolve_path(run.workspace)
        try:
            folder = await services.runs.worktree_of(run.id, home) or home
        except ConflictError:
            folder = home  # the worktree is gone already; the branch may not be
        if services.runs.uses(folder):
            raise ConflictError("folder_in_use", "A task is working in that folder.")
        await task_worktrees.remove_merged(
            services.settings.data_dir,
            home,
            folder,
            done.branch,
            str(pull["base"]["ref"]),
            str(pull["head"]["sha"]),
        )
