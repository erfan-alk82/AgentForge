"""Start a task from a labelled issue (#207, ADR 0057). Off until the project's owner turns it on.

Anyone can write an issue on a public repository, so a label counts only when a person who can
write to the repository set it, checked when the task starts. The task runs as the owner who
switched this on, asks before it changes anything, and stops when that person loses the role.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from agentforge import issue_work, repos
from agentforge.errors import AppError, ConflictError
from agentforge.github_service import GitHubClient, GitHubError
from agentforge.identity import (
    DEFAULT_PROJECT_ID,
    LOCAL_PRINCIPAL,
    Principal,
    ProjectScope,
    current_principal,
    current_scope,
    project_for_new_rows,
)
from agentforge.models import RunStatus, utcnow
from agentforge.services import Services

logger = logging.getLogger(__name__)

RULES_KEY = "github_labels"
SEEN_KEY = "github_labels_seen"
TICK_S = 120
MAX_WAIT_S = 1800
HINT_PAUSE_S = 10
REFRESH_EVERY = 6  # repositories are checked again every this many looks
# GitHub's names for people who can write; "maintain" is reported as "write".
CAN_WRITE = frozenset({"admin", "write"})


class LabelRule(BaseModel):
    enabled: bool = False
    label: str = Field(default="agentforge", min_length=1, max_length=50)
    provider_id: str = Field(default="", max_length=64)
    per_day: int = Field(default=3, ge=1, le=20)
    # "board": only add it to the task board; nothing runs until a person starts it.
    mode: Literal["start", "board"] = "start"
    # No new task once today's label tasks used this many tokens. 0: no limit.
    tokens_per_day: int = Field(default=0, ge=0)
    # One comment on the issue saying how the task stands, kept up to date.
    progress_comment: bool = False


class LabelStatus(LabelRule):
    started_today: int = 0
    last: str = ""


class _Seen(BaseModel):
    # issue number -> id of the label event already dealt with
    events: dict[str, int] = Field(default_factory=dict)
    day: str = ""
    count: int = 0
    run_id: str = ""
    last: str = ""
    number: int = 0  # the issue of run_id
    runs: list[str] = Field(default_factory=list)  # today's
    said: str = ""  # what the progress comment says now


def _key(base: str, project_id: str) -> str:
    return base if project_id == DEFAULT_PROJECT_ID else f"{base}:{project_id}"


async def status(services: Services, project_id: str, repo: str) -> LabelStatus:
    rules = await services.storage.get_setting(_key(RULES_KEY, project_id)) or {}
    stored = rules.get(repo.lower()) or {}
    seen = await _seen(services, project_id, repo)
    today = utcnow().date().isoformat()
    return LabelStatus(
        **LabelRule.model_validate(stored).model_dump(),
        started_today=seen.count if seen.day == today else 0,
        last=seen.last,
    )


async def trigger(services: Services, repo: str) -> str:
    """The label that starts tasks in this repository, lower case, or "" when none does."""
    rule = await status(services, project_for_new_rows(), repo)
    return rule.label.lower() if rule.enabled else ""


async def save(services: Services, project_id: str, repo: str, rule: LabelRule) -> None:
    """Keep the rule with the person who set it: the tasks run with their rights."""
    link = (await repos.load(services.storage, project_id)).find(repo)
    if link is None:
        raise ConflictError("repo_not_connected", "Connect the repository first.")
    if rule.enabled:
        if not link.workspace:
            raise ConflictError("no_folder", "Link a folder to the repository first.")
        if await services.storage.get_provider(rule.provider_id) is None:
            raise AppError("provider_missing", "Choose a model provider.")
    principal = current_principal.get() or LOCAL_PRINCIPAL
    key = _key(RULES_KEY, project_id)
    rules = await services.storage.get_setting(key) or {}
    stored = {**rule.model_dump(), "user_id": principal.user_id}
    await services.storage.set_setting(key, {**rules, repo.lower(): stored})


# What the progress comment says. Fixed words only: nothing a model or an issue wrote.
PROGRESS = {
    "running": "AgentForge is working on this.",
    "waiting": "AgentForge is waiting for a person's approval.",
    "completed": "AgentForge finished its task. A person reviews the result next.",
    "stopped": "AgentForge's task stopped before finishing.",
}


class LabelStarter:
    def __init__(self, services: Services) -> None:
        self._services = services
        self._task: asyncio.Task[None] | None = None
        self.hint = asyncio.Event()  # set by a webhook: look now instead of later
        self._listed: dict[str, str] = {}
        self._changed = False

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _loop(self) -> None:
        wait, rounds = TICK_S, 0
        while True:
            try:
                await asyncio.wait_for(self.hint.wait(), wait)
            except TimeoutError:
                pass
            # Many deliveries are still one look.
            await asyncio.sleep(HINT_PAUSE_S if self.hint.is_set() else 0)
            hinted = self.hint.is_set()
            self.hint.clear()
            rounds += 1
            try:
                changed = await self.tick()
                if rounds % REFRESH_EVERY == 0:
                    await self.refresh()
            except Exception:  # a failed round must not end the watching
                logger.exception("Could not look for labelled issues")
                changed = False
            # Slower while nothing changes.
            wait = TICK_S if changed or hinted else min(wait * 2, MAX_WAIT_S)

    async def refresh(self) -> None:
        """Check connected repositories again, unless their settings say not to."""
        for project in await self._services.storage.list_projects():
            connected = await repos.load(self._services.storage, project.id)
            for link in connected.repos:
                rules = connected.effective(link.repo)
                if rules is None or rules.auto_refresh is False:
                    continue
                try:
                    await self._as_project(project.id, link.repo)
                except Exception as exc:
                    logger.warning("%s was not checked again: %s", link.repo, exc)

    async def _as_project(self, project_id: str, repo: str) -> None:
        """Check one repository with the connection of someone who owns the project."""
        principals = [LOCAL_PRINCIPAL]
        for member in await self._services.projects.members(project_id):
            user = await self._services.storage.get_user(member.user_id)
            if member.role == "owner" and user is not None and not user.disabled:
                principals.append(Principal(user.id, user.name, is_admin=user.is_admin))
        for principal in principals:
            actor = current_principal.set(principal)
            scope = current_scope.set(ProjectScope(project_id, "owner", principal.is_admin))
            try:
                if await self._services.github.client() is not None:
                    await self._services.repos.refresh(repo)
                    return
            finally:
                current_scope.reset(scope)
                current_principal.reset(actor)

    async def tick(self, now: datetime | None = None) -> bool:
        """One look at every watched repository. True when something changed."""
        self._changed = False
        for project in await self._services.storage.list_projects():
            key = _key(RULES_KEY, project.id)
            rules = await self._services.storage.get_setting(key) or {}
            for repo, stored in rules.items():
                if not stored.get("enabled"):
                    continue
                try:
                    await self._as_owner(project.id, repo, stored, now or utcnow())
                except Exception as exc:  # one repository's trouble must not stop the others
                    logger.warning("Labelled issues of %s were not looked at: %s", repo, exc)
        return self._changed

    async def _as_owner(
        self, project_id: str, repo: str, stored: dict[str, Any], now: datetime
    ) -> None:
        principal = LOCAL_PRINCIPAL
        if stored.get("user_id") not in (None, LOCAL_PRINCIPAL.user_id):
            user = await self._services.storage.get_user(stored["user_id"])
            if user is None or user.disabled:
                return
            principal = Principal(user.id, user.name, is_admin=user.is_admin)
        role = (await self._services.projects.roles_of(principal)).get(project_id)
        if role != "owner":
            return
        actor = current_principal.set(principal)
        scope = current_scope.set(ProjectScope(project_id, role, principal.is_admin))
        try:
            await self._look(project_id, repo, LabelRule.model_validate(stored), now)
        finally:
            current_scope.reset(scope)
            current_principal.reset(actor)

    async def _look(self, project_id: str, repo: str, rule: LabelRule, now: datetime) -> None:
        link = (await repos.load(self._services.storage, project_id)).find(repo)
        client = await self._services.github.client()
        if link is None or client is None or not link.workspace:
            return
        seen = await _seen(self._services, project_id, repo)
        if rule.progress_comment:
            try:
                await self._report(client, project_id, repo, link.repo, seen)
            except (AppError, GitHubError) as exc:  # a comment must not hold up the next task
                logger.warning("The progress comment of %s was not updated: %s", repo, exc)
        if seen.day != now.date().isoformat():
            seen.day, seen.count, seen.runs = now.date().isoformat(), 0, []
        if seen.count >= rule.per_day:
            return
        if rule.tokens_per_day and await self._tokens(seen.runs) >= rule.tokens_per_day:
            seen.last = "Today's token budget for label tasks is used up."
            await self._keep(project_id, repo, seen)
            return
        # One at a time: two tasks in one folder would overwrite each other.
        if seen.run_id:
            previous = await self._services.storage.get_run(seen.run_id)
            if previous is not None and not previous.status.is_terminal:
                return
        params = {"labels": rule.label, "state": "open", "per_page": 30, "sort": "created"}
        found = await _get(client, f"/repos/{link.repo}/issues", params=params)
        listed = json.dumps([[i["number"], i.get("updated_at")] for i in found])
        self._changed |= self._listed.get(f"{project_id}:{repo}") != listed
        self._listed[f"{project_id}:{repo}"] = listed
        for item in found:
            if "pull_request" in item:
                continue
            number = str(item["number"])
            event = await _label_event(client, link.repo, number, rule.label)
            if event is None or seen.events.get(number) == event["id"]:
                continue
            # Written down first: after a crash it is not started a second time.
            seen.events[number] = event["id"]
            login = str((event.get("actor") or {}).get("login") or "")
            if not await _can_write(client, link.repo, login):
                seen.last = f"#{number}: {login} can't write to the repository, so nothing started."
                await self._keep(project_id, repo, seen)
                continue
            seen.count += 1
            await self._keep(project_id, repo, seen)
            try:
                if rule.mode == "board":
                    await issue_work.add_to_board(
                        self._services, link.repo, [int(number)], rule.provider_id
                    )
                    seen.last = f"#{number}: added to the task board."
                else:
                    seen.run_id = await self._start_task(link, int(number), rule)
                    seen.number, seen.said = int(number), ""
                    seen.runs.append(seen.run_id)
                    seen.last = f"#{number}: started."
            except AppError as exc:
                seen.last = f"#{number}: not started. {exc}"
            await self._keep(project_id, repo, seen)
            return

    async def _start_task(self, link: repos.ConnectedRepo, number: int, rule: LabelRule) -> str:
        from agentforge.api.routes import start_run
        from agentforge.api.schemas import RunCreate
        from agentforge.issues import IssueRef
        from agentforge.models import Permissions

        client = await self._services.github.client()
        folder = await self._services.workspaces.resolve_path(link.workspace or "")
        remote = await repos.origin_repo(folder, client.web_host if client else "")
        if remote is None or remote.lower() != link.repo.lower():
            raise ConflictError("wrong_remote", "The linked folder is not a clone of it.")
        body = RunCreate(
            task=f"Work on the GitHub issue {link.repo}#{number}.",
            issues=[IssueRef(repo=link.repo, number=number)],
            provider_id=rule.provider_id,
            workspace=link.workspace,
            permissions=Permissions(),  # nobody is watching: ask before anything changes
        )
        return (await start_run(body, self._services, always_ask=True)).id

    async def _tokens(self, run_ids: list[str]) -> int:
        total = 0
        for run_id in run_ids:
            run = await self._services.storage.get_run(run_id)
            total += (run.input_tokens + run.output_tokens) if run else 0
        return total

    async def _report(
        self, client: GitHubClient, project_id: str, repo: str, full: str, seen: _Seen
    ) -> None:
        """Keep the one progress comment of the current task up to date.

        Nobody is there to approve it, so it is posted only where comments are allowed.
        """
        connected = await repos.load(self._services.storage, project_id)
        rules = connected.effective(repo)
        run = await self._services.storage.get_run(seen.run_id) if seen.run_id else None
        if run is None or rules is None or rules.mode("comment") != "allowed":
            return
        state = {RunStatus.COMPLETED: "completed", RunStatus.AWAITING_APPROVAL: "waiting"}.get(
            run.status, "stopped" if run.status.is_terminal else "running"
        )
        if state == seen.said:
            return
        mark = f"<!-- agentforge:progress:{project_id}:{run.id} -->"
        body = f"{PROGRESS[state]}\n\n{mark}"
        mine = None
        for page in range(1, 11):
            found = await _get(
                client,
                f"/repos/{full}/issues/{seen.number}/comments",
                params={"per_page": 100, "page": page},
            )
            mine = next((c for c in found if mark in (c.get("body") or "")), None)
            if mine is not None or len(found) < 100:
                break
        if mine is None:
            path = f"/repos/{full}/issues/{seen.number}/comments"
            await client.request("POST", path, json={"body": body})
        elif mine.get("body") != body:
            path = f"/repos/{full}/issues/comments/{mine['id']}"
            await client.request("PATCH", path, json={"body": body})
        seen.said = state
        await self._keep(project_id, repo, seen)

    async def _keep(self, project_id: str, repo: str, seen: _Seen) -> None:
        key = _key(SEEN_KEY, project_id)
        stored = await self._services.storage.get_setting(key) or {}
        value = {**stored, repo.lower(): seen.model_dump()}
        await self._services.storage.set_setting(key, value)


async def _seen(services: Services, project_id: str, repo: str) -> _Seen:
    stored = await services.storage.get_setting(_key(SEEN_KEY, project_id)) or {}
    return _Seen.model_validate(stored.get(repo.lower()) or {})


async def _get(client: GitHubClient, path: str, **kwargs: Any) -> Any:
    try:
        return await client.request("GET", path, **kwargs)
    except GitHubError as exc:
        raise AppError("github_error", str(exc), status_code=502) from exc


async def _label_event(
    client: GitHubClient, repo: str, number: str, label: str
) -> dict[str, Any] | None:
    """The newest time the label was put on the issue, and by whom."""
    newest = None
    for page in range(1, 11):
        params = {"per_page": 100, "page": page}
        events = await _get(client, f"/repos/{repo}/issues/{number}/events", params=params)
        for event in events:
            name = (event.get("label") or {}).get("name", "")
            if event.get("event") == "labeled" and name.lower() == label.lower():
                newest = event
        if len(events) < 100:
            break
    return newest


async def _can_write(client: GitHubClient, repo: str, login: str) -> bool:
    if not login:
        return False
    try:
        found = await client.request("GET", f"/repos/{repo}/collaborators/{login}/permission")
    except GitHubError:
        return False  # not a collaborator, or it can't be told: don't start
    return found.get("permission") in CAN_WRITE
