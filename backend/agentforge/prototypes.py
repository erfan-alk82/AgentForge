"""A throwaway prototype on its own branch and worktree (ADR 0022). It is never merged."""

from __future__ import annotations

import asyncio
from pathlib import Path

from agentforge.gitops import git

BRANCH_PREFIX = "prototype/"


def folder(data_dir: Path, spec_id: str) -> Path:
    return data_dir.resolve() / "prototypes" / spec_id


async def open_branch(workspace: Path, target: Path, branch: str) -> Path:
    """Check out a new branch of the workspace's repository in `target`."""
    await git(workspace, "rev-parse", "--verify", "HEAD")
    prefix = await git(workspace, "rev-parse", "--show-prefix")
    await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
    await git(workspace, "worktree", "add", "-b", branch, str(target), "HEAD")
    # A workspace inside a bigger repository keeps the agent in the same subfolder.
    return target / prefix if prefix else target


async def discard(workspace: Path, target: Path, branch: str) -> None:
    """Delete the worktree and its branch, including anything uncommitted in it."""
    if not branch.startswith(BRANCH_PREFIX):
        raise ValueError("only prototype branches are discarded")
    if await asyncio.to_thread(target.exists):
        await git(workspace, "worktree", "remove", "--force", str(target))
    await git(workspace, "worktree", "prune")
    if await git(workspace, "branch", "--list", branch):
        await git(workspace, "branch", "-D", branch)
