"""Bringing a pull request's branch up to date by merging its base (#206, ADR 0055).

Never a rebase, never a force-push. Conflicts are left to the person, or to a follow-up task
they start, whose work goes out through the finish preview like any other.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from agentforge import finish, pull_requests, repos, reviews
from agentforge.errors import AppError, ConflictError
from agentforge.gitops import git, identity
from agentforge.services import Services

RESOLVE_TASK = (
    "The base branch was merged into this branch and left conflicts. Resolve every conflict "
    "marker so that both changes keep working, then run the checks. Do not commit."
)


@dataclass(frozen=True)
class Update:
    branch: str
    base: str
    base_sha: str
    head_sha: str
    behind: int  # commits of the base that the branch lacks
    unpushed: int  # commits here that the pull request lacks
    conflicts: bool
    merging: bool  # a merge with conflicts is waiting in the folder

    @property
    def digest(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


async def _open(services: Services, run_id: str) -> tuple[Path, finish.Outcome, str, str]:
    done, repo = await reviews.published(services, run_id)
    run = await services.runs.get(run_id)
    rules = (await repos.load(services.storage, run.project_id)).effective(repo)
    if rules is None or rules.mode("push") == "off":
        raise ConflictError("push_off", "This project turns pushing off for this repository.")
    await finish.refuse_foreign_commits(services, repo, done)
    home = await services.workspaces.resolve_path(run.workspace)
    folder = await services.runs.worktree_of(run.id, home) or home
    if await git(folder, "rev-parse", "--abbrev-ref", "HEAD") != done.branch:
        raise ConflictError("wrong_branch", f"Switch the folder back to {done.branch} first.")
    client = await finish.signed_in(services)
    pull = await finish.send(client, "GET", f"/repos/{repo}/pulls/{done.number}")
    return folder, done, str(pull["base"]["ref"]), repo


async def preview(services: Services, run_id: str) -> Update:
    folder, done, base, _ = await _open(services, run_id)
    client = await finish.signed_in(services)
    await git(folder, "fetch", "-q", "origin", base, env=await repos.git_env(client, folder))
    base_sha = await git(folder, "rev-parse", "FETCH_HEAD")
    behind = int(await git(folder, "rev-list", "--count", f"HEAD..{base_sha}"))
    unpushed = int(await git(folder, "rev-list", "--count", f"{done.sha}..HEAD"))
    in_progress = bool(await finish.merge_head(folder))
    conflicts = False
    if behind and not in_progress:
        try:
            await git(folder, "merge-tree", "--write-tree", "HEAD", base_sha)
        except AppError:
            conflicts = True
    head_sha = await git(folder, "rev-parse", "HEAD")
    return Update(done.branch, base, base_sha, head_sha, behind, unpushed, conflicts, in_progress)


async def _checked(services: Services, run_id: str, digest: str) -> tuple[Update, Path]:
    update = await preview(services, run_id)
    if update.digest != digest:
        raise ConflictError("preview_stale", "Something changed since you read it. Look again.")
    folder, _, _, _ = await _open(services, run_id)
    if await git(folder, "status", "--porcelain", "--untracked-files=no"):
        raise ConflictError("uncommitted", "Commit or discard the changes in that folder first.")
    return update, folder


async def apply(services: Services, run_id: str, digest: str) -> Update:
    """Merge the base and push, exactly when it merges cleanly."""
    async with pull_requests.lock(f"finish:{run_id}"):
        update, folder = await _checked(services, run_id, digest)
        if update.conflicts:
            raise ConflictError("merge_conflicts", "The merge has conflicts; resolve them first.")
        if not (update.behind or update.unpushed):
            return update
        if update.behind:
            who = await identity(folder)
            await git(folder, *who, "merge", "--no-edit", "-q", update.base_sha)
        client = await finish.signed_in(services)
        await git(
            folder, "push", "-q", "origin", update.branch, env=await repos.git_env(client, folder)
        )
        sha = await git(folder, "rev-parse", "HEAD")
        await finish.remember_push(services, run_id, update.branch, True, sha)
        return update


async def start_conflicts(services: Services, run_id: str, digest: str) -> str:
    """Leave the conflicting merge in the folder, for a task to resolve."""
    async with pull_requests.lock(f"finish:{run_id}"):
        update, folder = await _checked(services, run_id, digest)
        if not update.conflicts:
            raise ConflictError("no_conflicts", "There are no conflicts to resolve.")
        try:
            await git(folder, *await identity(folder), "merge", "--no-commit", update.base_sha)
        except AppError:
            pass  # that it stops on the conflicts is the point
        if not await finish.merge_head(folder):
            raise ConflictError("merge_failed", "Git could not start the merge in that folder.")
        return RESOLVE_TASK


async def abort(services: Services, run_id: str) -> None:
    async with pull_requests.lock(f"finish:{run_id}"):
        folder, _, _, _ = await _open(services, run_id)
        if await finish.merge_head(folder):
            await git(folder, "merge", "--abort")
