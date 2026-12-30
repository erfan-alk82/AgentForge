"""Turn a finished task about an issue into a commit, a push and a pull request (#205).

A person reads one preview of everything that will be sent and approves that exact thing. The
line that closes an issue is written here from the stored link, never from model or issue text.
Every step looks before it writes, so trying again never does it twice (ADR 0054).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from agentforge import pr_body, pr_template, pull_requests, repos, step_commits
from agentforge.agent.github_tools import add_to_pull
from agentforge.errors import AppError, ConflictError
from agentforge.github_service import GitHubClient, GitHubError
from agentforge.gitops import git, identity
from agentforge.models import RunRecord, RunStatus
from agentforge.services import Services
from agentforge.specs import slug
from agentforge.task_worktrees import work_tree

SETTING_PREFIX = "finished_runs"
MAX_FILES_SHOWN = 100


@dataclass(frozen=True)
class Options:
    """What the person chose in the preview."""

    close: bool = True  # "Closes", or "Refs" when only a part is done
    message: str = ""
    push: bool = True
    open_pull: bool = True
    comment: str = ""
    # Answers to review threads: (thread id, text).
    replies: tuple[tuple[int, str], ...] = ()
    per_step: bool = False  # one commit for each step the task recorded


@dataclass(frozen=True)
class Plan:
    repo: str
    head: str
    base: str
    message: str
    files: tuple[str, ...]
    commits: tuple[str, ...]  # already on the branch, not yet on the base
    title: str
    body: str
    draft: bool
    labels: tuple[str, ...]
    reviewers: tuple[str, ...]
    assignees: tuple[str, ...]
    comment: str
    note: str
    push: bool
    open_pull: bool
    tree: str  # exactly the files that would be committed
    replies: tuple[tuple[int, str], ...] = ()
    # The lists above are cut at MAX_FILES_SHOWN; these say how many there really are.
    file_count: int = 0
    commit_count: int | None = 0  # None: the base branch can't be read here
    # Commits made before the last one: (tree, message, files).
    steps: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    merge: str = ""  # the commit of the base being merged, if this finishes a merge

    @property
    def digest(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Outcome:
    branch: str
    committed: bool
    pushed: bool
    url: str | None
    number: int | None = None
    sha: str = ""  # the head AgentForge last pushed


async def preview(services: Services, run_id: str, options: Options) -> Plan:
    plan, _, _ = await _plan(services, run_id, options)
    return plan


async def apply(services: Services, run_id: str, options: Options, digest: str) -> Outcome:
    async with pull_requests.lock(f"finish:{run_id}"):
        plan, folder, number = await _plan(services, run_id, options)
        if plan.digest != digest:
            raise ConflictError("preview_stale", "Something changed since you read it. Look again.")
        committed = await _commit(folder, plan)
        url, pull, sha = None, None, ""
        if plan.push:
            client = await signed_in(services)
            await git(
                folder, "push", "-u", "origin", plan.head, env=await repos.git_env(client, folder)
            )
            sha = await git(folder, "rev-parse", "HEAD")
            # Written down at once: if what follows fails, a retry must know this push was ours.
            mine = await remember_push(services, run_id, plan.head, committed, sha)
            url, pull = mine.url, mine.number
            if plan.open_pull:
                url, pull = await _open_pull(client, plan)
            if pull is not None:
                for thread, text in plan.replies:
                    await _reply_once(client, plan.repo, pull, thread, run_id, text)
            if plan.comment:
                await comment_once(client, plan.repo, number, run_id, plan.comment)
        outcome = Outcome(plan.head, committed, plan.push, url, pull, sha)
        await services.storage.set_setting(f"{SETTING_PREFIX}:{run_id}", asdict(outcome))
        return outcome


async def remember_push(
    services: Services, run_id: str, branch: str, committed: bool, sha: str
) -> Outcome:
    """Record the branch's new head for this task and those it follows up on."""
    mine = await state_of(services, run_id) or Outcome(branch, committed, True, None)
    mine = replace(mine, branch=branch, pushed=True, sha=sha)
    run = await services.storage.get_run(run_id)
    parent = run.parent_run_id if run else None
    while parent:
        earlier = await state_of(services, parent)
        if earlier is None or earlier.branch != branch:
            break
        await services.storage.set_setting(
            f"{SETTING_PREFIX}:{parent}", asdict(replace(earlier, sha=sha))
        )
        if mine.number is None:
            mine = replace(mine, url=earlier.url, number=earlier.number)
        run = await services.storage.get_run(parent)
        parent = run.parent_run_id if run else None
    await services.storage.set_setting(f"{SETTING_PREFIX}:{run_id}", asdict(mine))
    return mine


async def state_of(services: Services, run_id: str) -> Outcome | None:
    stored = await services.storage.get_setting(f"{SETTING_PREFIX}:{run_id}")
    return Outcome(**stored) if stored else None


async def _plan(services: Services, run_id: str, options: Options) -> tuple[Plan, Path, int]:
    run = await services.runs.get(run_id)
    issue = await _issue_of(services, run)
    client = await signed_in(services)
    connected = await repos.load(services.storage, run.project_id)
    link = connected.find(issue.repo)
    rules = connected.effective(issue.repo)
    if link is None or rules is None:
        raise ConflictError("repo_not_connected", "That repository is no longer connected.")
    home = await services.workspaces.resolve_path(run.workspace)
    folder = await services.runs.worktree_of(run.id, home) or home
    remote = await repos.origin_repo(folder, client.web_host)
    if remote is None or remote.lower() != link.repo.lower():
        raise ConflictError("wrong_remote", f"The task's folder is not a clone of {link.repo}.")
    if options.push and rules.mode("push") == "off":
        raise ConflictError("push_off", "This project turns pushing off for this repository.")
    open_pull = options.push and options.open_pull
    if open_pull and rules.mode("open_prs") == "off":
        raise ConflictError("pull_off", "This project turns pull requests off for it.")
    comment = options.comment.strip() if options.push else ""
    if comment and rules.mode("comment") == "off":
        raise ConflictError("comment_off", "This project turns comments off for it.")

    default = link.default_branch or "main"
    base = rules.base_branch or default
    # A follow-up goes on with the branch its task was published on.
    earlier = await state_of(services, run.parent_run_id) if run.parent_run_id else None
    head = rules.branch(slug(issue.title), run.id[:6])
    if earlier is not None and earlier.number is not None:
        await refuse_foreign_commits(services, link.repo, earlier)
        head = earlier.branch
    elif folder != home:
        # A task from the board already has its branch.
        head = await git(folder, "branch", "--show-current") or head
    if head.lower() in {base.lower(), default.lower()}:
        raise AppError("invalid_branch", "The work branch can't be the base branch.")
    redact = await pull_requests.redactor(services, client, run.workspace)
    subject = pr_body.title_for(issue.title, redact)
    message = options.message.strip() or rules.commit_message(issue.title)
    message = pr_body.defuse(redact(message))
    tree, files = await work_tree(folder)
    commits = await _commits(folder, base)
    merge = await merge_head(folder)
    if merge and await _markers(folder, tree, files):
        raise ConflictError("conflicts_left", "Some files still have conflict markers.")
    if not files and commits == () and not merge:
        raise ConflictError("nothing_to_commit", "There is nothing new to commit.")
    steps: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    if options.per_step and files and not merge:
        recorded = await step_commits.of(services.storage, run.id)
        steps = await step_commits.plan(folder, recorded, message)
    keyword = "Closes" if options.close else "Refs"
    summary = pr_body.inline(run.result or "", redact, 1500)
    closing = f"{keyword} #{issue.number}"
    template = None
    if rules.pr_template and open_pull:
        try:
            template = await pr_template.fetch(client, link.repo, base)
        except GitHubError as exc:
            raise AppError("github_error", str(exc), status_code=502) from exc
    if template:
        summary = pr_template.fill(template, summary).strip()
    body = "\n\n".join(p for p in (summary, closing) if p)
    note = ""
    if options.close and base != default:
        note = f"GitHub closes issues only for pull requests into {default}, not {base}."
    plan = Plan(
        repo=link.repo,
        head=head,
        base=base,
        message=message,
        files=files[:MAX_FILES_SHOWN],
        commits=(commits or ())[:MAX_FILES_SHOWN],
        file_count=len(files),
        commit_count=None if commits is None else len(commits),
        title=subject,
        body=body,
        draft=bool(rules.pr_draft),
        labels=tuple(rules.labels or ()),
        reviewers=tuple(rules.reviewers or ()),
        assignees=tuple(rules.assignees or ()),
        comment=comment,
        note=note,
        push=options.push,
        open_pull=open_pull,
        tree=tree,
        steps=steps,
        merge=merge,
        replies=tuple((i, pr_body.defuse(t.strip())) for i, t in options.replies if t.strip())
        if open_pull
        else (),
    )
    if merge:
        plan = replace(plan, note=f"{plan.note} This completes the merge of {base}.".strip())
    if options.per_step and not steps:
        plan = replace(plan, note=f"{plan.note} No steps were recorded: one commit.".strip())
    if not open_pull:
        plan = replace(plan, title="", body="", labels=(), reviewers=(), assignees=())
    return plan, folder, issue.number


async def _issue_of(services: Services, run: RunRecord) -> Any:
    if run.status is not RunStatus.COMPLETED:
        raise ConflictError("run_not_done", "Only a finished task can be committed.")
    attached = await services.issues.of_run(run.id)
    if not attached or len({a.repo for a in attached}) != 1:
        raise ConflictError("no_issue", "This needs a task about issues of one repository.")
    return attached[0]


async def merge_head(folder: Path) -> str:
    try:
        return await git(folder, "rev-parse", "-q", "--verify", "MERGE_HEAD")
    except AppError:
        return ""


async def _markers(folder: Path, tree: str, files: tuple[str, ...]) -> bool:
    if not files:
        return False
    try:
        await git(folder, "grep", "-q", "-E", "^(<<<<<<<|>>>>>>>) ", tree, "--", *files)
    except AppError:
        return False  # git grep exits 1 when nothing matches
    return True


async def _commits(folder: Path, base: str) -> tuple[str, ...] | None:
    try:
        found = await git(folder, "log", "--format=%h %s", f"origin/{base}..HEAD")
    except AppError:
        return None  # not the same as "none": the preview says so
    return tuple(found.splitlines())


async def _commit(folder: Path, plan: Plan) -> bool:
    if await git(folder, "rev-parse", "--abbrev-ref", "HEAD") != plan.head:
        exists = await git(folder, "branch", "--list", plan.head)
        await git(
            folder, "switch", plan.head if exists else "-c", *(() if exists else (plan.head,))
        )
    if not plan.files and not plan.merge:
        return False
    if (await work_tree(folder))[0] != plan.tree:
        raise ConflictError("preview_stale", "The files changed since you read them. Look again.")
    for tree, message, _ in plan.steps:
        await step_commits.commit(folder, tree, message)
    await git(folder, "read-tree", plan.tree)  # exactly what was shown, nothing staged besides
    changed = await git(folder, "write-tree") != await git(folder, "rev-parse", "HEAD^{tree}")
    if changed or plan.merge:
        await git(folder, *await identity(folder), "commit", "-q", "-m", plan.message)
    return True


async def signed_in(services: Services) -> GitHubClient:
    client = await services.github.client()
    if client is None:
        raise ConflictError("github_not_connected", "Connect GitHub in Integrations first.")
    return client


async def send(client: GitHubClient, method: str, path: str, **kwargs: Any) -> Any:
    try:
        return await client.request(method, path, **kwargs)
    except GitHubError as exc:
        raise AppError("github_error", str(exc), status_code=502) from exc


async def _open_pull(client: GitHubClient, plan: Plan) -> tuple[str, int]:
    """The branch's pull request, opened only when there is none yet."""
    params = {"head": f"{plan.repo.split('/')[0]}:{plan.head}", "state": "open"}
    found = await send(client, "GET", f"/repos/{plan.repo}/pulls", params=params)
    if found:
        return str(found[0]["html_url"]), int(found[0]["number"])
    payload = {"title": plan.title, "body": plan.body, "head": plan.head, "base": plan.base}
    if plan.draft:
        payload["draft"] = True
    pull = await send(client, "POST", f"/repos/{plan.repo}/pulls", json=payload)
    rules = repos.RepoSettings(
        labels=list(plan.labels),
        reviewers=list(plan.reviewers),
        assignees=list(plan.assignees),
    )
    await add_to_pull(client, plan.repo, int(pull["number"]), rules)
    return str(pull["html_url"]), int(pull["number"])


async def _already_said(client: GitHubClient, path: str, marker: str) -> bool:
    for page in range(1, 21):
        found = await send(client, "GET", path, params={"per_page": 100, "page": page})
        if any(marker in (c.get("body") or "") for c in found):
            return True
        if len(found) < 100:
            break
    return False


async def comment_once(
    client: GitHubClient, repo: str, number: int, run_id: str, text: str
) -> None:
    marker = f"<!-- agentforge:{run_id} -->"
    path = f"/repos/{repo}/issues/{number}/comments"
    if await _already_said(client, path, marker):
        return
    body = f"{pr_body.defuse(text)}\n\n{marker}"
    await send(client, "POST", path, json={"body": body})


async def refuse_foreign_commits(services: Services, repo: str, done: Outcome) -> None:
    """A branch someone else pushed to is the owner's again."""
    client = await signed_in(services)
    pull = await send(client, "GET", f"/repos/{repo}/pulls/{done.number}")
    if pull.get("state") != "open":
        raise ConflictError("pull_closed", "The pull request is closed.")
    head = pull["head"]
    if head["sha"] != done.sha or (head.get("repo") or {}).get("full_name", repo) != repo:
        raise ConflictError("foreign_commits", "Someone else pushed to this pull request.")


async def _reply_once(
    client: GitHubClient, repo: str, number: int, thread: int, run_id: str, text: str
) -> None:
    marker = f"<!-- agentforge:{run_id}:{thread} -->"
    path = f"/repos/{repo}/pulls/{number}/comments"
    if await _already_said(client, path, marker):
        return
    await send(client, "POST", f"{path}/{thread}/replies", json={"body": f"{text}\n\n{marker}"})
