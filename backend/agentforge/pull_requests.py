"""Open or update the pull request of a finished task or spec (ADR 0037).

A person asks for a preview, reads the exact title and body, and confirms it by its digest.
Publishing builds the body again and refuses when anything differs, so what was approved
is what is sent.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from agentforge import pr_body, pr_template, repos
from agentforge.agent.github_tools import add_to_pull
from agentforge.agent.graph import UNUSABLE_REVIEW
from agentforge.config import Settings
from agentforge.errors import AppError, ConflictError
from agentforge.github_service import GitHubClient, GitHubError, check_repo
from agentforge.gitops import git
from agentforge.models import RunEvent, RunRecord, SpecRecord, TaskRecord
from agentforge.repos import RepoSettings
from agentforge.services import Services
from agentforge.specs import slug

BRANCH = re.compile(r"^(?!-)[A-Za-z0-9._/-]{1,200}$")
# One publish at a time per spec, so two clicks can't open two pull requests.
_LOCKS: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


@dataclass(frozen=True)
class Preview:
    repo: str
    head: str
    base: str
    title: str
    body: str
    # The open pull request that would be updated; None: a new one is opened.
    number: int | None
    url: str | None
    # The commit on `head` when this was written.
    sha: str = ""
    # Whether that commit holds exactly the files the latest run ended with.
    checked: bool = False

    @property
    def digest(self) -> str:
        shown = [self.repo, self.head, self.base, self.title, self.body, self.number]
        return hashlib.sha256(json.dumps(shown).encode("utf-8")).hexdigest()


def branch_name(
    granularity: str, spec: SpecRecord, task: TaskRecord, rules: RepoSettings | None = None
) -> str:
    """The branch agents are asked to push, and the one a preview looks for."""
    rules = rules or RepoSettings()
    if granularity == "spec":
        return rules.branch("spec", spec.id[:8])
    return rules.branch(slug(task.title), task.id[:6])


def task_runs_key(task_id: str) -> str:
    return f"task_runs:{task_id}"


def lock(key: str) -> asyncio.Lock:
    """One publisher at a time for the same work."""
    return _LOCKS[key]


async def preview(
    services: Services,
    task_id: str,
    *,
    repo: str | None = None,
    head: str | None = None,
    base: str | None = None,
) -> Preview:
    task = await services.tracker.get(task_id)
    found, _ = await _build(services, task, repo=repo, head=head, base=base)
    return found


async def publish(
    services: Services, task_id: str, *, repo: str, head: str, base: str, digest: str
) -> tuple[Preview, int, str]:
    """Send what was previewed. Returns it with the pull request's number and address."""
    task = await services.tracker.get(task_id)
    async with _LOCKS[task.spec_id]:
        found, covered = await _build(services, task, repo=repo, head=head, base=base)
        if found.digest != digest:
            raise ConflictError(
                "preview_stale", "The pull request changed since you read it. Look at it again."
            )
        client = await _client(services)
        if found.number is None:
            connected = await repos.load(services.storage)
            rules = connected.effective(found.repo)
            payload = {"title": found.title, "body": found.body, "head": head, "base": base}
            if rules and rules.pr_draft:
                payload["draft"] = True
            pull = await _github(client, "POST", f"/repos/{found.repo}/pulls", json=payload)
            await add_to_pull(client, found.repo, int(pull["number"]), rules)
        else:
            payload = {"title": found.title, "body": found.body}
            path = f"/repos/{found.repo}/pulls/{found.number}"
            pull = await _github(client, "PATCH", path, json=payload)
        for item in covered:
            if item.status == "done" and item.pr_url != pull["html_url"]:
                await services.tracker.save(item, pr_url=pull["html_url"])
    return found, int(pull["number"]), str(pull["html_url"])


async def _build(
    services: Services,
    task: TaskRecord,
    *,
    repo: str | None,
    head: str | None,
    base: str | None,
) -> tuple[Preview, list[TaskRecord]]:
    if task.status != "done":
        raise ConflictError("task_not_done", "Only a done task gets a pull request.")
    if not task.spec_id:
        raise ConflictError(
            "task_from_issue", "Publish this task with Finish on its run, which names the issue."
        )
    spec = await services.specs.get(task.spec_id)
    project = await services.storage.get_project(spec.project_id)
    granularity = project.pr_granularity if project else "task"
    covered = [task]
    if granularity == "spec":
        covered = [t for t in await services.tracker.list() if t.spec_id == spec.id]
    client = await _client(services)
    repo = repo or await _remote_repo(spec.workspace, client.web_host)
    try:
        repo = check_repo(repo)
    except GitHubError as exc:
        raise AppError("invalid_repo", str(exc)) from exc

    existing, follows = await _own_pull(client, repo, covered)
    if existing is not None:
        head, base = existing["head"]["ref"], existing["base"]["ref"]
    connected = await repos.load(services.storage, spec.project_id)
    rules = connected.effective(repo)
    head = head or branch_name(granularity, spec, task, rules)
    if base is None and rules is not None:
        base = rules.base_branch
    if base is None:
        base = str((await _github(client, "GET", f"/repos/{repo}"))["default_branch"])
    for branch in (head, base):
        if not BRANCH.match(branch):
            raise AppError("invalid_branch", "That is not a valid branch name.")
    if head == base:
        raise AppError("invalid_branch", "The branch to merge and its target are the same.")
    if existing is None:
        await _refuse_foreign_pull(client, repo, head)
    try:
        commit = await client.request("GET", f"/repos/{repo}/commits/{quote(head, safe='/')}")
    except GitHubError as exc:
        if exc.status in (404, 422):
            raise ConflictError(
                "branch_not_pushed", f"Branch {head} is not on GitHub. Push it first."
            ) from exc
        raise AppError("github_error", str(exc), status_code=502) from exc

    redact = await redactor(services, client, spec.workspace)
    tasks, cost, checked_tree = await _evidence(services, covered)
    link, note = await _spec_file(client, repo, commit["sha"], spec)
    evidence = pr_body.Evidence(
        spec_title=spec.title,
        criteria=_criteria(spec),
        tasks=tasks,
        cost=cost,
        match=_match(commit, checked_tree),
        spec_link=link,
        spec_note=note,
        follows=follows,
        notes=()
        if spec.status == "approved"
        else ("**The specification is not approved as it now reads.**",),
    )
    subject = spec.title if granularity == "spec" else task.title
    body = pr_body.render(evidence, redact)
    if rules and rules.pr_template:
        try:
            template = await pr_template.fetch(client, repo, base)
        except GitHubError as exc:
            raise AppError("github_error", str(exc), status_code=502) from exc
        if template:
            body = pr_template.fill(template, body)
    return (
        Preview(
            repo=repo,
            head=head,
            base=base,
            title=pr_body.title_for(subject, redact),
            body=body,
            number=int(existing["number"]) if existing else None,
            url=str(existing["html_url"]) if existing else None,
            sha=str(commit["sha"]),
            checked=commit["commit"]["tree"]["sha"] == checked_tree,
        ),
        covered,
    )


# -- GitHub ------------------------------------------------------------------


async def _client(services: Services) -> GitHubClient:
    client = await services.github.client()
    if client is None:
        raise ConflictError(
            "github_not_connected", "Connect GitHub in Integrations to open pull requests."
        )
    return client


async def _github(client: GitHubClient, method: str, path: str, **kwargs: Any) -> Any:
    try:
        return await client.request(method, path, **kwargs)
    except GitHubError as exc:
        raise AppError("github_error", str(exc), status_code=502) from exc


async def _remote_repo(workspace: str, web_host: str) -> str:
    try:
        remote = await git(Path(workspace), "remote", "get-url", "origin")
    except AppError:
        remote = ""
    host = re.escape(web_host)
    match = re.match(
        rf"^(?:https://(?:[^@/]+@)?{host}/|ssh://git@{host}(?::\d+)?/|git@{host}:)"
        r"([^/]+/[^/]+?)(?:\.git)?/?$",
        remote,
    )
    if match is None:
        raise ConflictError(
            "repo_unknown",
            "The workspace has no GitHub remote named origin. Enter the repository.",
        )
    return match.group(1)


async def _own_pull(
    client: GitHubClient, repo: str, covered: list[TaskRecord]
) -> tuple[dict[str, Any] | None, str]:
    """The open pull request these tasks already have, else the address of a closed one."""
    address = re.compile(
        rf"^https://{re.escape(client.web_host)}/{re.escape(repo)}/pull/(\d+)$", re.IGNORECASE
    )
    numbers = {
        int(match.group(1)): item.pr_url
        for item in covered
        if item.pr_url and (match := address.match(item.pr_url))
    }
    follows = ""
    for number, url in sorted(numbers.items(), reverse=True):
        pull = await _github(client, "GET", f"/repos/{repo}/pulls/{number}")
        if pull["state"] == "open":
            return pull, ""
        follows = follows or str(url)
    return None, follows


async def _refuse_foreign_pull(client: GitHubClient, repo: str, head: str) -> None:
    owner = repo.split("/")[0]
    params = {"head": f"{owner}:{head}", "state": "open"}
    found = await _github(client, "GET", f"/repos/{repo}/pulls", params=params)
    if found:
        raise ConflictError(
            "branch_has_pull_request",
            f"Branch {head} already has pull request #{found[0]['number']}, which belongs to "
            "other work. Push this work on its own branch.",
        )


async def _spec_file(
    client: GitHubClient, repo: str, sha: str, spec: SpecRecord
) -> tuple[str, str]:
    """A public link to the spec on the pushed commit, when it is there."""
    missing = "The specification file is not on this branch; its criteria are below."
    if spec.path is None:
        return "", missing
    try:
        prefix = await git(Path(spec.workspace), "rev-parse", "--show-prefix")
    except AppError:
        prefix = ""
    path = quote(f"{prefix}{spec.path}", safe="/")
    try:
        found = await client.request("GET", f"/repos/{repo}/contents/{path}", params={"ref": sha})
        text = base64.b64decode(found["content"]).decode("utf-8", errors="replace")
    except (GitHubError, KeyError, TypeError, binascii.Error):
        return "", missing
    link = f"https://{client.web_host}/{repo}/blob/{sha}/{path}"
    if text.replace("\r\n", "\n").rstrip() != spec.body.rstrip():
        return link, "**The file on this branch differs from the approved text.**"
    return link, ""


def _match(commit: dict[str, Any], checked_tree: str | None) -> str:
    sha = str(commit["sha"])[:12]
    if checked_tree is None:
        return f"at {sha}; it could not be compared with what was checked"
    if commit["commit"]["tree"]["sha"] == checked_tree:
        return f"at {sha}, holding exactly the files the latest run ended with"
    return f"**at {sha}, which DIFFERS from the files the latest run ended with**"


async def redactor(services: Services, client: GitHubClient, workspace: str) -> pr_body.Redactor:
    """What must not leave this installation, for text about this workspace."""
    secrets = list(client.tokens)
    for record in await services.storage.list_providers():
        secrets += [record.api_key or "", record.base_url or ""]
        secrets.append(urlsplit(record.base_url or "").netloc)
    folders = _own_folders(services.settings)
    return pr_body.Redactor(secrets=tuple(secrets), workspace=workspace, folders=folders)


def _own_folders(settings: Settings) -> tuple[str, ...]:
    own = (settings.data_dir, *settings.workspace_roots, Path.home())
    # Resolved: a relative name such as "data" would match ordinary words.
    return tuple(str(folder.resolve()) for folder in own)


# -- what was recorded -------------------------------------------------------


def _criteria(spec: SpecRecord) -> tuple[str, ...]:
    """The criteria as the owner approved them; the draft's when the section is gone."""
    section = re.search(
        r"^## Acceptance criteria[ \t]*$(.*?)(?=^## |\Z)", spec.body, re.MULTILINE | re.DOTALL
    )
    if section is not None:
        found = re.findall(r"^\s*[-*]\s+(?:\[[ xX]\]\s*)?(.+)$", section.group(1), re.MULTILINE)
        if found:
            return tuple(found)
    return tuple(spec.draft.acceptance_criteria) if spec.draft else ()


async def _evidence(
    services: Services, covered: list[TaskRecord]
) -> tuple[tuple[pr_body.TaskEvidence, ...], pr_body.Cost, str | None]:
    """Each task's latest run, the cost of every run, and the files the newest one left."""
    found: list[tuple[str, pr_body.TaskEvidence, str | None]] = []
    cost = pr_body.Cost(usd=0.0)
    for task in covered:
        runs, complete = await _runs_of(services, task)
        if not complete:
            cost = _unknown(cost, "earlier attempts were not recorded")
        latest: tuple[RunRecord, list[RunEvent]] | None = None
        for run_id in runs:
            run = await services.storage.get_run(run_id)
            if run is None:
                cost = _unknown(cost, "a run is gone")
                continue
            events = await services.storage.list_events(run.id)
            cost = _add_cost(cost, run, events)
            latest = (run, events)
        if latest is None:
            if task.status == "done":
                cost = _unknown(cost, "a task has no run")
            found.append(("", pr_body.TaskEvidence(task.title, task.status), None))
            continue
        run, events = latest
        item = _task_evidence(task, run, events)
        if not await services.projects.sees_transcript(run):
            item = _without_transcript(item)
        recorded = _last(events, "run.evidence")
        tree = recorded.data.get("tree") if recorded else None
        found.append((run.created_at.isoformat(), item, tree))
    found.sort(key=lambda entry: entry[0])
    newest_tree = found[-1][2] if found else None
    return tuple(item for _, item, _ in found), cost, newest_tree


async def _runs_of(services: Services, task: TaskRecord) -> tuple[list[str], bool]:
    """The task's runs, oldest first, and whether that is certainly all of them."""
    saved = await services.storage.get_setting(task_runs_key(task.id))
    runs = list(saved.get("runs", [])) if saved else []
    complete = bool(saved and saved.get("complete")) or task.run_id is None
    if task.run_id and task.run_id not in runs:
        runs.append(task.run_id)
        complete = False
    return runs, complete


def _last(events: list[RunEvent], kind: str) -> RunEvent | None:
    return next((event for event in reversed(events) if event.type == kind), None)


def _task_evidence(
    task: TaskRecord, run: RunRecord, events: list[RunEvent]
) -> pr_body.TaskEvidence:
    started = _last(events, "run.started")
    configured = started.data.get("checks") if started else None
    outputs = {
        e.data.get("call_id"): str(e.data.get("output", ""))
        for e in events
        if e.type == "tool.result"
    }
    results: dict[str, pr_body.Check] = {}
    for event in events:
        if event.type == "verification.completed":
            data = event.data
            results[data["check"]] = pr_body.Check(
                data["check"],
                data.get("command", ""),
                bool(data.get("passed")),
                outputs.get(data.get("call_id")),
            )
    checks = None
    if configured is not None:
        labels = [*configured, *(label for label in results if label not in configured)]
        checks = tuple(results.get(label) or pr_body.Check(label) for label in labels)
    notes = [str(e.data.get("message", "")) for e in events if e.type == "acceptance.notice"]
    return pr_body.TaskEvidence(
        title=task.title,
        status=task.status,
        run_status=run.status.value,
        checks=checks,
        review=_reviewed(events),
        notes=tuple(dict.fromkeys(filter(None, notes))),
    )


def _reviewed(events: list[RunEvent]) -> pr_body.Review | None:
    model: dict[str, Any] = {}
    review = None
    for event in events:
        if event.type == "review.model":
            model = event.data
        elif event.type == "review.completed":
            data = event.data
            summary = str(data.get("summary", ""))
            automatic = bool(data.get("automatic"))
            usable = not summary.startswith(UNUSABLE_REVIEW)
            review = pr_body.Review(
                verdict=str(data.get("verdict", "")),
                summary=summary,
                issues=tuple(str(issue) for issue in data.get("issues", [])),
                automatic=automatic,
                usable=usable,
                model="" if automatic else str(model.get("model", "")),
                independent=None if automatic else model.get("independent"),
            )
    return review


def _without_transcript(item: pr_body.TaskEvidence) -> pr_body.TaskEvidence:
    """Another member's run: verdicts are shared, what was said and printed is not."""
    checks = item.checks
    if checks is not None:
        checks = tuple(replace(check, command="", output=None) for check in checks)
    review = item.review
    if review is not None:
        review = replace(review, summary="", issues=())
    note = "Details are left out: another member started this run and doesn't share it."
    return replace(item, checks=checks, review=review, notes=(note,))


def _unknown(cost: pr_body.Cost, why: str) -> pr_body.Cost:
    return replace(cost, usd=None, why_unknown=cost.why_unknown or why)


def _add_cost(cost: pr_body.Cost, run: RunRecord, events: list[RunEvent]) -> pr_body.Cost:
    cost = replace(
        cost,
        input_tokens=cost.input_tokens + run.input_tokens,
        output_tokens=cost.output_tokens + run.output_tokens,
        attempts=cost.attempts + 1,
    )
    recorded = _last(events, "run.evidence")
    if recorded is None:
        return _unknown(cost, "a run did not record what it used")
    usage = recorded.data.get("usage", [])
    models = dict.fromkeys([*cost.models, *(str(u.get("model", "")) for u in usage)])
    cost = replace(cost, models=tuple(filter(None, models)))
    if any(e.type == "run.resumed" for e in events):
        return _unknown(cost, "a run was interrupted and resumed")
    if any(u.get("cost") is None for u in usage):
        return _unknown(cost, "a model has no configured price")
    if cost.usd is None:
        return cost
    return replace(cost, usd=cost.usd + sum(float(u["cost"]) for u in usage))
