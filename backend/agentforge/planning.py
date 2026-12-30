"""Milestones, Projects and epics of a connected repository: read, and import (#207)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from agentforge import finish, issue_work, repos
from agentforge.errors import AppError, ConflictError
from agentforge.github_service import GitHubClient, GitHubError
from agentforge.models import TaskRecord
from agentforge.services import Services

_PROJECTS = """query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) { projectsV2(first: 20) { nodes { number title url } } }
}"""


class Milestone(BaseModel):
    number: int
    title: str
    open_issues: int


class Board(BaseModel):
    number: int
    title: str
    url: str


class Planning(BaseModel):
    milestones: list[Milestone]
    # None: GitHub did not say (an older server, or a token without that right).
    projects: list[Board] | None


async def _connected(services: Services, repo: str) -> tuple[str, GitHubClient]:
    connected = await repos.load(services.storage)
    link = connected.find(repo)
    rules = connected.effective(repo)
    if link is None or rules is None or rules.mode("read") == "off":
        raise ConflictError("repo_not_connected", "Connect this repository to the project.")
    return link.repo, await finish.signed_in(services)


async def read(services: Services, repo: str) -> Planning:
    repo, client = await _connected(services, repo)
    found = await finish.send(client, "GET", f"/repos/{repo}/milestones", params={"per_page": 100})
    owner, name = repo.split("/", 1)
    projects = None
    try:
        data = await client.graphql(_PROJECTS, {"owner": owner, "name": name})
        projects = [Board.model_validate(n) for n in data["repository"]["projectsV2"]["nodes"]]
    except (GitHubError, KeyError, TypeError, ValueError):
        pass
    return Planning(milestones=[Milestone.model_validate(m) for m in found], projects=projects)


async def import_tasks(
    services: Services, repo: str, provider_id: str, *, milestone: int | None, epic: int | None
) -> list[TaskRecord]:
    """The open issues of a milestone or epic onto the task board. Nothing starts."""
    if (milestone is None) == (epic is None):
        raise AppError("invalid_import", "Choose a milestone or an epic.")
    repo, client = await _connected(services, repo)
    if milestone is not None:
        path, params = f"/repos/{repo}/issues", {"milestone": str(milestone), "state": "open"}
    else:
        path, params = f"/repos/{repo}/issues/{epic}/sub_issues", {}
    numbers: list[int] = []
    for page in range(1, 11):
        query: dict[str, Any] = {**params, "per_page": 100, "page": page}
        found = await finish.send(client, "GET", path, params=query)
        numbers += [
            int(i["number"])
            for i in found
            if "pull_request" not in i
            and i.get("state", "open") == "open"
            # A sub-issue may live in another repository; that one is not this board's.
            and str(i.get("repository_url", f"/{repo}")).lower().endswith(f"/{repo.lower()}")
        ]
        if len(found) < 100:
            break
    if not numbers:
        raise ConflictError("nothing_to_import", "There are no open issues there.")
    if len(numbers) > issue_work.MAX_BOARD_ISSUES:
        raise ConflictError(
            "too_many_issues",
            f"{len(numbers)} issues; the most at once is {issue_work.MAX_BOARD_ISSUES}.",
        )
    return await issue_work.add_to_board(services, repo, numbers, provider_id)
