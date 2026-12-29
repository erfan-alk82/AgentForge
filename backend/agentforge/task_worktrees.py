"""A git worktree and branch for each tracked task, and who may run beside whom (ADR 0042).

Only folders this module created, under `<data>/worktrees`, are ever removed, and one holding
uncommitted or unpushed work only when the owner says so.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from agentforge import task_source
from agentforge.acceptance import TEST_TASK_TITLE
from agentforge.errors import AppError, ConflictError
from agentforge.gitops import git, identity
from agentforge.models import SpecRecord, TaskRecord
from agentforge.projectmem import MEMORY_DIR

if TYPE_CHECKING:
    from agentforge.services import Services

FOLDER = "worktrees"
PREFIX = "agentforge/"
# Held while a task starts, so two starts can't both pass the overlap check.
STARTING = asyncio.Lock()
# Never committed for the user, and not counted as work that could be lost.
LEFT_OUT = tuple(
    f":(exclude,glob)**/{name}/**"
    for name in ("__pycache__", "node_modules", ".pytest_cache", ".projectmem")
)


def overlap(first: list[str], second: list[str]) -> bool:
    """Whether two tasks may touch the same file. Unknown files count as overlapping."""
    one, other = _paths(first), _paths(second)
    if one is None or other is None:
        return True
    return any(a == b or a in b.parents or b in a.parents for a in one for b in other)


def _paths(files: list[str]) -> list[PurePosixPath] | None:
    paths = []
    for name in files:
        path = PurePosixPath(name.strip().replace("\\", "/").casefold())
        # A pattern, a path outside or the folder itself says nothing about which files.
        if not path.parts or path.is_absolute() or ".." in path.parts or set("*?[") & set(name):
            return None
        paths.append(path)
    return paths or None


async def repository(workspace: Path) -> Path | None:
    """The repository that can give this folder worktrees; None: it works as it always did."""
    try:
        await git(workspace, "rev-parse", "--verify", "-q", "HEAD")
        prefix = await git(workspace, "rev-parse", "--show-prefix")
        # A folder git ignores or never committed would be empty in a worktree.
        if prefix and not await git(workspace, "ls-files", "--", "."):
            return None
        common = await git(workspace, "rev-parse", "--git-common-dir")
    except AppError:
        return None
    return (workspace / common).resolve()


async def commit_work(folder: Path, branch: str, title: str) -> bool:
    """Commit what is left uncommitted on the task's branch. False: nothing to commit."""
    top = Path(await git(folder, "rev-parse", "--show-toplevel"))
    if await git(top, "branch", "--show-current") != branch:
        return False
    if not await _dirty(top):
        return False
    await git(top, "add", "-A", "--", ".", *LEFT_OUT)
    await git(top, *await identity(top), "commit", "-q", "-m", f"AgentForge: {title[:200]}")
    return True


async def prepare(
    data_dir: Path, workspace: Path, branch: str, dependencies: list[str]
) -> tuple[Path, Path]:
    """Open (or reopen) the worktree of `branch`, holding the work it depends on.

    Returns the worktree and the folder in it that matches the workspace.
    """
    target = await asyncio.to_thread(_folder_of, data_dir, branch)
    prefix = await git(workspace, "rev-parse", "--show-prefix")
    registered = await _checked_out(workspace, target)
    if registered and not await asyncio.to_thread(target.exists):
        await _unregister(workspace, target)  # its folder was deleted by hand
        registered = None
    if registered != branch:
        if await asyncio.to_thread(target.exists):
            raise ConflictError(
                "worktree_in_the_way",
                f"{target} exists but isn't on {branch}. Look at it, then remove it.",
            )
        await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
        if await _exists(workspace, branch):
            await git(workspace, "worktree", "add", str(target), branch)
        else:
            await git(workspace, "worktree", "add", "-b", branch, str(target), "HEAD")
    head = await git(workspace, "rev-parse", "HEAD")
    if not await _dirty(target) and await _contains(workspace, head, branch):
        # Nothing of its own yet: start from what the workspace has now.
        await git(target, "merge", "-q", "--ff-only", head)
    for other in dependencies:
        if not await _exists(workspace, other) or await _contains(target, "HEAD", other):
            continue
        try:
            await git(target, *await identity(target), "merge", "-q", "--no-edit", other)
        except AppError as exc:
            try:
                await git(target, "merge", "--abort")
            except AppError:
                pass  # it never got as far as merging
            raise ConflictError(
                "dependency_conflict",
                f"This task builds on {other}, which doesn't merge cleanly. Merge that "
                "branch into the workspace first.",
            ) from exc
    return target, target / prefix if prefix else target


async def remove(
    data_dir: Path, workspace: Path, target: Path, branch: str, *, force: bool = False
) -> bool:
    """Remove a task's worktree; its branch too once merged. True: the branch is gone.

    Without `force`, refuses while anything in it exists nowhere else.
    """
    if not branch.startswith(PREFIX) or not await asyncio.to_thread(_is_ours, data_dir, target):
        raise ConflictError("worktree_not_ours", "AgentForge did not create that worktree.")
    present = await asyncio.to_thread(target.exists)
    if present and await _checked_out(workspace, target) != branch:
        raise ConflictError(
            "worktree_changed", f"{target} is no longer on {branch}; remove it yourself."
        )
    exists = await _exists(workspace, branch)
    merged = exists and await _merged(workspace, branch)
    if not force:
        if present and await _dirty(target):
            raise ConflictError(
                "worktree_uncommitted", f"{target} has changes that aren't committed."
            )
        if exists and not merged and await _unpushed(workspace, branch):
            raise ConflictError(
                "worktree_unpushed", f"Branch {branch} has commits that aren't pushed or merged."
            )
    if present or await _checked_out(workspace, target):
        await _unregister(workspace, target)
    if exists and (merged or force):
        await git(workspace, "branch", "-D", branch)
        return True
    return not exists


async def remove_merged(
    data_dir: Path, workspace: Path, folder: Path, branch: str, base: str, head: str
) -> None:
    """Delete a branch whose pull request is merged, and the worktree it was made in.

    `head` is the commit that was merged: anything newer, or uncommitted, is kept.
    """
    if not await _exists(workspace, branch):
        return
    if await git(workspace, "rev-parse", f"refs/heads/{branch}") != head:
        raise ConflictError("branch_ahead", f"{branch} has commits that were not merged.")
    ours = folder != workspace
    if ours and not await asyncio.to_thread(_is_ours, data_dir, folder):
        raise ConflictError("worktree_not_ours", "AgentForge did not create that worktree.")
    on_it = await git(folder, "rev-parse", "--abbrev-ref", "HEAD") == branch
    if on_it and await _dirty(folder):
        raise ConflictError("worktree_uncommitted", f"{folder} has changes that aren't committed.")
    if ours:
        await _unregister(workspace, folder)
    elif on_it:
        await git(workspace, "switch", base)
    await git(workspace, "branch", "-D", branch)


def _folder_of(data_dir: Path, branch: str) -> Path:
    return data_dir.resolve() / FOLDER / branch.removeprefix(PREFIX)


def _is_ours(data_dir: Path, target: Path) -> bool:
    return target.resolve().is_relative_to(data_dir.resolve() / FOLDER)


async def _unregister(workspace: Path, target: Path) -> None:
    # Forced for git's sake: callers have checked what matters. Never `worktree prune`,
    # which would also forget worktrees that AgentForge did not create.
    await git(workspace, "worktree", "remove", "--force", str(target))


async def work_tree(folder: Path) -> tuple[str, tuple[str, ...]]:
    """The tree a commit of everything would have, and the files it changes."""
    with tempfile.TemporaryDirectory() as scratch:
        index = Path(scratch) / "index"
        await git(folder, "read-tree", "HEAD", index=index)
        await git(folder, "add", "-A", "--", ".", *LEFT_OUT, index=index)
        if await _only_our_ignores(folder):
            await git(folder, "rm", "--cached", "-q", "--", ".gitignore", index=index)
        tree = await git(folder, "write-tree", index=index)
        names = await git(folder, "diff", "--cached", "--name-only", "HEAD", index=index)
    return tree, tuple(names.splitlines())


async def _only_our_ignores(folder: Path) -> bool:
    """A new .gitignore that only hides AgentForge's own notes is not part of the work."""
    path = folder / ".gitignore"
    if not path.is_file() or await git(folder, "ls-files", "--", ".gitignore"):
        return False
    lines = [line.strip() for line in path.read_text("utf-8", errors="replace").splitlines()]
    return all(line.startswith((f"{MEMORY_DIR}/", "#")) or not line for line in lines)


async def _dirty(folder: Path) -> bool:
    return bool(
        await git(folder, "status", "--porcelain", "--untracked-files=all", "--", ".", *LEFT_OUT)
    )


async def _exists(root: Path, branch: str) -> bool:
    return bool(await git(root, "branch", "--list", branch))


async def _contains(root: Path, holder: str, commit: str) -> bool:
    try:
        await git(root, "merge-base", "--is-ancestor", commit, holder)
    except AppError:
        return False
    return True


async def _merged(workspace: Path, branch: str) -> bool:
    """Whether the branch adds nothing to the workspace, however it was merged."""
    if await _contains(workspace, "HEAD", branch):
        return True
    try:
        tree = (await git(workspace, "merge-tree", "--write-tree", "HEAD", branch)).split()[0]
    except AppError:
        return False  # conflicts, or a git too old to tell
    return tree == await git(workspace, "rev-parse", "HEAD^{tree}")


async def _unpushed(workspace: Path, branch: str) -> bool:
    count = await git(workspace, "rev-list", "--count", branch, "--not", "HEAD", "--remotes")
    return count != "0"


async def _checked_out(workspace: Path, target: Path) -> str | None:
    """The branch of the repository's worktree at `target`, or None if there is none."""
    listing = await git(workspace, "worktree", "list", "--porcelain")
    return await asyncio.to_thread(_branch_at, listing, target)


def _branch_at(listing: str, target: Path) -> str | None:
    found = False
    for line in listing.splitlines():
        key, _, value = line.partition(" ")
        if key == "worktree":
            found = Path(value).resolve() == target.resolve()
        elif key == "branch" and found:
            return value.removeprefix("refs/heads/")
    return None


# -- tracked tasks ------------------------------------------------------------


async def refuse_overlap(services: Services, task: TaskRecord) -> None:
    """Raise while a running task may touch the same files. Call while holding STARTING."""
    workspace = await task_source.workspace_of(services.storage, task)
    home = await repository(Path(workspace)) if workspace else None
    if home is None:
        return
    for other in await services.tracker.list():
        if other.id == task.id or other.status != "in_progress":
            continue
        theirs = await task_source.workspace_of(services.storage, other)
        if theirs is None or await repository(Path(theirs)) != home:
            continue
        # One branch can't be worked on twice (a project with one pull request per spec).
        shared = task.branch and task.branch == other.branch
        same_spec = (
            bool(task.spec_id)
            and task.spec_id == other.spec_id
            and await _one_branch_per_spec(services, await services.specs.get(task.spec_id))
        )
        if shared or same_spec or overlap(task.files, other.files):
            raise ConflictError(
                "task_overlaps",
                f"Wait for “{other.title}” to finish: it may change the same files.",
            )


async def _one_branch_per_spec(services: Services, spec: SpecRecord) -> bool:
    project = await services.storage.get_project(spec.project_id)
    return project is not None and project.pr_granularity == "spec"


async def open_for(
    services: Services, task: TaskRecord, folder_path: str, branch: str
) -> Path | None:
    """The folder a task's run works in, or None to work in the workspace as before."""
    workspace = Path(folder_path)
    if task.runner_id or await repository(workspace) is None:
        return None
    await sweep(services)
    dependencies = []
    for other in await services.storage.list_tasks():
        # The acceptance tests are needed by every task of their spec.
        tests = (
            bool(task.spec_id) and other.spec_id == task.spec_id and other.title == TEST_TASK_TITLE
        )
        if other.id == task.id or other.status != "done" or not other.branch:
            continue
        if other.id in task.depends_on or tests:
            if other.worktree and await asyncio.to_thread(Path(other.worktree).is_dir):
                await commit_work(Path(other.worktree), other.branch, other.title)
            dependencies.append(other.branch)
    target, folder = await prepare(services.settings.data_dir, workspace, branch, dependencies)
    current = await services.storage.get_task(task.id) or task
    await services.tracker.save(current, branch=branch, worktree=str(target))
    return folder


async def sweep(services: Services) -> None:
    """Remove the worktrees of finished tasks whose work the workspace already has."""
    tasks = await services.tracker.list()
    running = {t.worktree for t in tasks if t.status == "in_progress" and t.worktree}
    unfinished = {t.worktree for t in tasks if t.status != "done" and t.worktree}
    for task in tasks:
        if not task.worktree or task.worktree in running | unfinished:
            continue
        folder_path = await task_source.workspace_of(services.storage, task)
        target = Path(task.worktree)
        if folder_path is None or services.runs.uses(target):
            continue
        workspace = Path(folder_path)
        try:
            if await _exists(workspace, task.branch) and not await _merged(workspace, task.branch):
                continue
            await remove(services.settings.data_dir, workspace, target, task.branch)
        except AppError:
            continue  # it keeps what it holds
        await _forget(services, task.worktree, branch_gone=True)


async def discard(services: Services, task: TaskRecord, *, force: bool) -> None:
    """Remove a task's worktree. `force` is the owner's OK to lose what only it holds."""
    if not task.worktree:
        raise ConflictError("no_worktree", "This task has no worktree.")
    folder_path = await task_source.workspace_of(services.storage, task)
    if folder_path is None:
        raise ConflictError("no_worktree", "The repository of this task is not known any more.")
    target = Path(task.worktree)
    async with STARTING:
        sharing = [t for t in await services.tracker.list() if t.worktree == task.worktree]
        if any(t.status == "in_progress" for t in sharing) or services.runs.uses(target):
            raise ConflictError("worktree_busy", "A run is working in it. Cancel it first.")
        gone = await remove(
            services.settings.data_dir,
            Path(folder_path),
            target,
            task.branch,
            force=force,
        )
        await _forget(services, task.worktree, branch_gone=gone)


async def _forget(services: Services, worktree: str, *, branch_gone: bool) -> None:
    for task in await services.storage.list_tasks():
        if task.worktree == worktree:
            changes = {"worktree": "", "branch": ""} if branch_gone else {"worktree": ""}
            await services.tracker.save(task, **changes)
