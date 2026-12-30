"""GitHub repositories connected to a project, and the rules each one gives (#202, ADR 0052).

Stored as one project setting, so it is erased with its project and never seen by another.
A repository that isn't connected has no rules: tools behave as they did before.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.github_service import GitHubClient, GitHubError, GitHubService, check_repo
from agentforge.gitops import git
from agentforge.identity import DEFAULT_PROJECT_ID, scoped_key
from agentforge.models import MergePolicy, utcnow
from agentforge.storage_contract import StorageBackend

SETTING_KEY = "github_repos"
AVAILABLE_PAGES = 5  # 500 repositories; anything else can be typed as owner/name
BRANCH = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}(?<![./])$")

Action = Literal["read", "comment", "open_issues", "push", "open_prs"]
Mode = Literal["off", "ask", "allowed"]
# What an agent may do in a connected repository until the owner says otherwise.
DEFAULT_ACTIONS: dict[Action, Mode] = {
    "read": "allowed",
    "comment": "ask",
    "open_issues": "ask",
    "push": "ask",
    "open_prs": "ask",
}
DEFAULT_BRANCH_PATTERN = "agentforge/{slug}-{id}"
Name = Annotated[str, Field(min_length=1, max_length=100)]


class RepoSettings(BaseModel):
    """One set of choices. None means "not said here": the next level decides."""

    model_config = ConfigDict(extra="forbid")

    base_branch: str | None = None
    branch_pattern: str | None = Field(default=None, max_length=100)
    commit_style: str | None = Field(default=None, max_length=200)
    pr_draft: bool | None = None
    labels: list[Name] | None = Field(default=None, max_length=10)
    reviewers: list[Name] | None = Field(default=None, max_length=10)
    assignees: list[Name] | None = Field(default=None, max_length=10)
    actions: dict[Action, Mode] = Field(default_factory=dict)
    ci_fix_attempts: int | None = Field(default=None, ge=0, le=5)
    merge_policy: MergePolicy | None = None
    protected_paths: list[Name] | None = Field(default=None, max_length=50)
    # Used when a task in the linked folder names none of its own.
    agent_id: str | None = Field(default=None, max_length=64)
    workflow_id: str | None = Field(default=None, max_length=64)
    model_tier: Literal["local", "economy", "mid", "strong"] | None = None
    # Replace the project's commands for work in this repository.
    test_command: str | None = Field(default=None, max_length=1000)
    lint_command: str | None = Field(default=None, max_length=1000)
    pr_template: bool | None = None
    # Check rights and health again now and then, in the background. None means yes.
    auto_refresh: bool | None = None

    @field_validator("base_branch")
    @classmethod
    def _branch(cls, value: str | None) -> str | None:
        if value and not BRANCH.match(value):
            raise ValueError("That is not a valid branch name.")
        return value or None

    @field_validator("branch_pattern")
    @classmethod
    def _pattern(cls, value: str | None) -> str | None:
        if not value:
            return None
        sample = value.replace("{slug}", "a").replace("{id}", "1")
        if "{id}" not in value or not BRANCH.match(sample):
            raise ValueError("A branch pattern is a branch name with {id}, and may use {slug}.")
        return value

    @field_validator("commit_style")
    @classmethod
    def _style(cls, value: str | None) -> str | None:
        if not value:
            return None
        if "{title}" not in value:
            raise ValueError("A commit message style must contain {title}.")
        return value

    def over(self, defaults: RepoSettings) -> RepoSettings:
        """These choices, with `defaults` for whatever isn't said here."""
        own = self.model_dump(exclude_none=True, exclude={"actions"})
        base = defaults.model_dump(exclude={"actions"})
        return RepoSettings(**{**base, **own}, actions={**defaults.actions, **self.actions})

    def mode(self, action: Action) -> Mode:
        return self.actions.get(action, DEFAULT_ACTIONS[action])

    def branch(self, slug: str, ident: str) -> str:
        pattern = self.branch_pattern or DEFAULT_BRANCH_PATTERN
        return pattern.replace("{slug}", slug).replace("{id}", ident)

    def commit_message(self, title: str) -> str:
        return (self.commit_style or "{title}").replace("{title}", title)


class Rights(BaseModel):
    private: bool
    read_code: bool
    push: bool
    read_issues: bool
    read_pulls: bool
    read_checks: bool


class Health(BaseModel):
    checked_at: datetime
    error: str | None = None
    rate_remaining: int | None = None
    token_expires: str | None = None


class ConnectedRepo(BaseModel):
    repo: str
    workspace: str | None = None
    default_branch: str | None = None
    rights: Rights | None = None
    health: Health | None = None
    settings: RepoSettings = Field(default_factory=RepoSettings)


class Repositories(BaseModel):
    defaults: RepoSettings = Field(default_factory=RepoSettings)
    repos: list[ConnectedRepo] = Field(default_factory=list)

    def find(self, repo: str) -> ConnectedRepo | None:
        # GitHub treats owner and name without regard to case.
        return next((r for r in self.repos if r.repo.lower() == repo.lower()), None)

    def effective(self, repo: str) -> RepoSettings | None:
        """The rules for a connected repository; None for one that isn't connected."""
        found = self.find(repo)
        return found.settings.over(self.defaults) if found else None

    # Set for a task that was given text from a private repository (#204).
    private_source: bool = Field(default=False, exclude=True)

    def for_private_source(self) -> Repositories:
        return self.model_copy(update={"private_source": True})

    def may_leak(self, repo: str | None) -> bool:
        """Whether writing to `repo` could publish a private repository's text."""
        if not self.private_source:
            return False
        link = self.find(repo) if repo else None
        return link is None or link.rights is None or not link.rights.private

    def effective_in(self, workspace: str) -> RepoSettings:
        """The rules for work in a folder: its repository's, else the project's defaults."""
        found = next((r for r in self.repos if r.workspace == workspace), None)
        return found.settings.over(self.defaults) if found else self.defaults


class AvailableRepo(BaseModel):
    repo: str
    private: bool


def remote_repo(remote: str, web_host: str) -> str | None:
    """owner/name from a clone address on this GitHub host."""
    found = re.search(
        rf"(?:^|//|@){re.escape(web_host)}[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", remote
    )
    return found[1] if found else None


async def origin_repo(folder: Path, web_host: str) -> str | None:
    try:
        return remote_repo(await git(folder, "remote", "get-url", "origin"), web_host)
    except AppError:
        return None


async def git_env(client: GitHubClient, folder: Path) -> dict[str, str]:
    """The environment to fetch or push in `folder`: the key of its repository's connection."""
    try:
        return client.git_env(await origin_repo(folder, client.web_host))
    except GitHubError as exc:
        raise AppError("github_auth", str(exc)) from exc


async def load(storage: StorageBackend, project_id: str | None = None) -> Repositories:
    """The connected repositories of `project_id`, or of the request's project."""
    key = scoped_key(SETTING_KEY) if project_id is None else projects_key(project_id)
    stored = await storage.get_setting(key)
    return Repositories.model_validate(stored) if stored else Repositories()


def projects_key(project_id: str) -> str:
    return SETTING_KEY if project_id == DEFAULT_PROJECT_ID else f"{SETTING_KEY}:{project_id}"


class RepoService:
    def __init__(self, storage: StorageBackend, github: GitHubService) -> None:
        self._storage = storage
        self._github = github

    async def list(self) -> Repositories:
        return await load(self._storage)

    async def available(self, query: str = "") -> list[AvailableRepo]:
        client = await self._client()
        found: list[AvailableRepo] = []
        for page in range(1, AVAILABLE_PAGES + 1):
            params = {"per_page": 100, "page": page, "sort": "pushed"}
            items = await _ask(client, "/user/repos", params=params)
            found.extend(
                AvailableRepo(repo=i["full_name"], private=bool(i["private"]))
                for i in items
                if query.lower() in i["full_name"].lower()
            )
            if len(items) < 100:
                break
        return found[:100]

    async def connect(self, repo: str, workspace: str | None) -> Repositories:
        repo = _checked(repo)
        stored = await self.list()
        if stored.find(repo):
            raise ConflictError("repo_connected", "This repository is already connected.")
        await self._check_workspace(stored, workspace, repo)
        added = await self._looked_at(ConnectedRepo(repo=repo, workspace=workspace))
        return await self._save(stored, [*stored.repos, added])

    async def refresh(self, repo: str) -> Repositories:
        stored = await self.list()
        found = _found(stored, repo)
        try:
            found = await self._looked_at(found)
        except AppError as exc:
            # Keep what was last seen, and say it could not be checked now.
            health = Health(checked_at=utcnow(), error=exc.message)
            found = found.model_copy(update={"health": health})
        return await self._save(stored, _replaced(stored, found))

    async def update(
        self, repo: str, workspace: str | None, settings: RepoSettings
    ) -> Repositories:
        stored = await self.list()
        found = _found(stored, repo)
        if workspace != found.workspace:
            await self._check_workspace(stored, workspace, found.repo)
        changed = found.model_copy(update={"workspace": workspace, "settings": settings})
        return await self._save(stored, _replaced(stored, changed))

    async def set_defaults(self, settings: RepoSettings) -> Repositories:
        stored = await self.list()
        return await self._save(stored.model_copy(update={"defaults": settings}), stored.repos)

    async def disconnect(self, repo: str) -> Repositories:
        """Forget the link. Nothing on GitHub or in the folder is touched."""
        stored = await self.list()
        found = _found(stored, repo)
        return await self._save(stored, [r for r in stored.repos if r.repo != found.repo])

    async def suggest_workspace(self, repo: str, folders: Mapping[str, Path]) -> str | None:
        """Which of the project's workspaces is already a clone of `repo`."""
        host = (await self._client()).web_host
        for path, folder in folders.items():
            found = await origin_repo(folder, host)
            if found and found.lower() == repo.lower():
                return path
        return None

    async def _save(self, stored: Repositories, repos: list[ConnectedRepo]) -> Repositories:
        result = stored.model_copy(update={"repos": sorted(repos, key=lambda r: r.repo.lower())})
        await self._storage.set_setting(scoped_key(SETTING_KEY), result.model_dump(mode="json"))
        return result

    async def _check_workspace(
        self, stored: Repositories, workspace: str | None, repo: str
    ) -> None:
        if workspace is None:
            return
        if workspace not in {w.path for w in await self._storage.list_workspaces()}:
            raise NotFoundError("workspace_not_found", "That workspace is not in this project.")
        if any(r.workspace == workspace and r.repo != repo for r in stored.repos):
            raise ConflictError("workspace_linked", "That workspace is linked to another one.")

    async def _client(self) -> GitHubClient:
        client = await self._github.client()
        if client is None:
            raise ConflictError("github_not_connected", "Connect GitHub in Integrations first.")
        return client

    async def _looked_at(self, link: ConnectedRepo) -> ConnectedRepo:
        """The link with its rights and health as GitHub reports them for this person."""
        client = await self._client()
        try:
            info, headers = await client.get_with_headers(f"/repos/{link.repo}")
        except GitHubError as exc:
            raise AppError("github_error", str(exc), status_code=502) from exc
        base = f"/repos/{info['full_name']}"
        branch = str(info["default_branch"])
        allowed = info.get("permissions") or {}
        rights = Rights(
            private=bool(info["private"]),
            read_code=bool(allowed.get("pull")),
            push=bool(allowed.get("push")),
            read_issues=await _can(client, f"{base}/issues"),
            read_pulls=await _can(client, f"{base}/pulls"),
            read_checks=await _can(client, f"{base}/commits/{branch}/check-runs"),
        )
        remaining = headers.get("x-ratelimit-remaining")
        health = Health(
            checked_at=utcnow(),
            rate_remaining=int(remaining) if remaining and remaining.isdigit() else None,
            token_expires=headers.get("github-authentication-token-expiration"),
        )
        update = {"repo": info["full_name"], "default_branch": branch}
        return link.model_copy(update={**update, "rights": rights, "health": health})


async def _ask(client: GitHubClient, path: str, **kwargs: Any) -> Any:
    try:
        return await client.request("GET", path, **kwargs)
    except GitHubError as exc:
        raise AppError("github_error", str(exc), status_code=502) from exc


async def _can(client: GitHubClient, path: str) -> bool:
    try:
        await client.request("GET", path, params={"per_page": 1})
    except GitHubError:
        return False
    return True


def _checked(repo: str) -> str:
    try:
        return check_repo(repo.strip())
    except GitHubError as exc:
        raise AppError("invalid_repo", str(exc)) from exc


def _found(stored: Repositories, repo: str) -> ConnectedRepo:
    found = stored.find(repo)
    if found is None:
        raise NotFoundError("repo_not_connected", "This repository is not connected.")
    return found


def _replaced(stored: Repositories, changed: ConnectedRepo) -> list[ConnectedRepo]:
    return [changed if r.repo.lower() == changed.repo.lower() else r for r in stored.repos]
