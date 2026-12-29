"""Working on issues (#204): tracked tasks without a specification, handing an issue to the
product owner, taking several onto the task board, and what already belongs to an issue.

A task from an issue has no specification (`spec_id` is empty), so where it works and which
issue it is for are kept here. Tasks that have one are unchanged and still need it approved.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, Literal

from agentforge import pull_requests
from agentforge.errors import AppError, ConflictError
from agentforge.github_service import GitHubError
from agentforge.identity import project_for_new_rows
from agentforge.issues import IssueDetail, IssueRef, briefing
from agentforge.models import SpecRecord, TaskRecord
from agentforge.repos import load
from agentforge.run_marks import SPEC_ISSUE_PREFIX
from agentforge.task_source import SETTING_PREFIX, QuickTask, quick

if TYPE_CHECKING:
    from agentforge.services import Services

MAX_BOARD_ISSUES = 20
MAX_RUNS_SEARCHED = 200
# Above any of these, a short spec is worth its time.
LONG_BODY_CHARS = 1500
MANY_CHECKBOXES = 4
MANY_COMMENTS = 10
BLOCKED_BY = re.compile(r"(?i)\b(?:blocked by|depends on)\b[\s:*]*((?:#\d+(?:[\s,]|and )*)+)")

Size = Literal["quick", "planned"]


def suggest(issue: IssueDetail) -> tuple[Size, str]:
    """A guess at which way to work, by size. The person decides."""
    reasons = []
    if "epic" in {label.lower() for label in issue.labels}:
        reasons.append("it is labelled epic")
    if len(issue.body) > LONG_BODY_CHARS:
        reasons.append("its description is long")
    if issue.body.count("- [ ]") >= MANY_CHECKBOXES:
        reasons.append("it lists several things to do")
    if len(issue.discussion) >= MANY_COMMENTS:
        reasons.append("it has a long discussion")
    if reasons:
        return "planned", f"Plan it first: {', '.join(reasons)}."
    return "quick", "It looks small enough to do directly."


async def _linked_folder(services: Services, repo: str) -> tuple[str, str]:
    link = (await load(services.storage)).find(repo)
    if link is None:
        raise ConflictError("repo_not_connected", "Connect this repository to the project.")
    if not link.workspace:
        raise ConflictError("repo_not_linked", "Link a folder to this repository first.")
    return link.repo, link.workspace


async def _blocked_by(services: Services, issue: IssueDetail) -> set[int]:
    """The issues of the same repository this one waits for."""
    found: set[int] = set()
    for match in BLOCKED_BY.finditer(issue.body):
        found.update(int(n) for n in re.findall(r"#(\d+)", match[1]))
    client = await services.github.client()
    assert client is not None  # the issue was just read with it
    path = f"/repos/{issue.repo}/issues/{issue.number}/dependencies/blocked_by"
    try:
        items = await client.request("GET", path, params={"per_page": 100})
    except GitHubError as exc:
        if exc.status not in (404, 410):  # a server without issue dependencies
            raise AppError("github_error", str(exc), status_code=502) from exc
        items = []
    own = f"/repos/{issue.repo}".lower()
    found.update(
        int(i["number"]) for i in items if str(i.get("repository_url", "")).lower().endswith(own)
    )
    return found - {issue.number}


def in_order(waits_for: dict[int, set[int]]) -> list[int]:
    """Blockers before what they block. A loop keeps the order the numbers were chosen in."""
    ordered: list[int] = []
    seen: set[int] = set()

    def visit(number: int) -> None:
        if number in seen:
            return
        seen.add(number)
        for other in sorted(waits_for[number] & waits_for.keys()):
            visit(other)
        ordered.append(number)

    for number in waits_for:
        visit(number)
    return ordered


async def _open_tasks(services: Services, repo: str) -> dict[int, TaskRecord]:
    found: dict[int, TaskRecord] = {}
    for task in await services.tracker.list():
        if task.spec_id or task.status == "done":
            continue
        source = await quick(services.storage, task.id)
        if source and source.repo == repo:
            found[source.number] = task
    return found


async def add_to_board(
    services: Services, repo: str, numbers: Iterable[int], provider_id: str
) -> list[TaskRecord]:
    """A task for each issue, waiting for the chosen issues that block it.

    Adding an issue that already has an unfinished task returns that task.
    """
    wanted = list(dict.fromkeys(numbers))
    if not wanted or len(wanted) > MAX_BOARD_ISSUES:
        raise AppError("invalid_issues", f"Choose 1 to {MAX_BOARD_ISSUES} issues.")
    await services.providers.get(provider_id)
    repo, workspace = await _linked_folder(services, repo)
    async with pull_requests.lock(f"board:{project_for_new_rows()}"):
        issues = {n: await services.issues.get(repo, n) for n in wanted}
        waits_for = {n: await _blocked_by(services, issues[n]) for n in wanted}
        existing = await _open_tasks(services, repo)
        tasks: dict[int, TaskRecord] = {}
        for number in in_order(waits_for):
            if number in existing:
                tasks[number] = existing[number]
                continue
            issue = issues[number]
            after = [tasks[n].id for n in sorted(waits_for[number]) if n in tasks]
            task = await services.tracker.add_without_spec(
                issue.title[:200], f"Issue {repo}#{number}: {issue.url}", after
            )
            source = QuickTask(workspace, provider_id, repo, number)
            await services.storage.set_setting(f"{SETTING_PREFIX}:{task.id}", asdict(source))
            tasks[number] = task
        return list(tasks.values())


async def _specs_of(services: Services, repo: str, number: int) -> list[SpecRecord]:
    found = []
    for spec in await services.specs.list():
        stored = await services.storage.get_setting(f"{SPEC_ISSUE_PREFIX}:{spec.id}")
        if stored and stored["repo"] == repo and stored["number"] == number:
            found.append(spec)
    return found


async def plan(services: Services, repo: str, number: int, provider_id: str) -> SpecRecord:
    """Hand the issue to the product owner. Asking again returns the same specification."""
    repo, workspace = await _linked_folder(services, repo)
    async with pull_requests.lock(f"plan:{project_for_new_rows()}:{repo}#{number}"):
        if existing := await _specs_of(services, repo, number):
            return existing[0]
        issue = await services.issues.get(repo, number)
        request = f"{issue.title}\n\n{briefing(issue)}"
        spec = await services.specs.create(request, workspace, provider_id)
        source = {"repo": repo, "number": number, "private": issue.private}
        await services.storage.set_setting(f"{SPEC_ISSUE_PREFIX}:{spec.id}", source)
        return spec


async def belonging(services: Services, repo: str, number: int) -> dict[str, Any]:
    """The AgentForge tasks and specifications of one issue."""
    link = (await load(services.storage)).find(repo)
    repo = link.repo if link else repo
    ref = IssueRef(repo=repo, number=number)
    board = []
    for task in await services.tracker.list():
        if task.spec_id:
            continue
        source = await quick(services.storage, task.id)
        if source and (source.repo, source.number) == (ref.repo, ref.number):
            board.append(task)
    runs = []
    for run in await services.storage.list_runs(limit=MAX_RUNS_SEARCHED):
        attached = await services.issues.of_run(run.id)
        if any((a.repo, a.number) == (ref.repo, ref.number) for a in attached):
            runs.append(run)
    return {"tasks": board, "runs": runs, "specs": await _specs_of(services, repo, number)}
