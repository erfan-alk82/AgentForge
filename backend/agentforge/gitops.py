"""The few git commands the product-owner flow needs, with the repository's hooks off."""

from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path

from agentforge.errors import AppError

GIT_TIMEOUT_S = 60.0
# A path that doesn't exist: looking after a folder must not run what its hooks ask for.
_SAFE = ("-c", "core.hooksPath=.agentforge-no-hooks", "-c", "core.fsmonitor=false")


async def git(
    root: Path, *args: str, index: Path | None = None, env: dict[str, str] | None = None
) -> str:
    """Run one git command in `root` and return its output.

    `index` is used instead of the repository's own, which is then left alone.
    `env` adds to the environment, for example to sign in when pushing.
    """
    extra = {**(env or {}), **({"GIT_INDEX_FILE": str(index)} if index else {})}
    return await asyncio.to_thread(_git, root, args, extra)


def _git(root: Path, args: tuple[str, ...], extra: dict[str, str]) -> str:
    try:
        done = subprocess.run(
            ["git", *_SAFE, "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_S,
            check=False,
            env={**os.environ, **extra} if extra else None,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AppError("git_failed", "Could not run git in this workspace.") from exc
    if done.returncode != 0:
        detail = (done.stderr.strip().splitlines() or ["unknown error"])[-1]
        raise AppError("git_failed", f"git {args[0]} failed: {detail[:300]}")
    return done.stdout.strip()


async def commit_file(root: Path, relative: str, content: str, message: str) -> None:
    """Write one file in the repository and commit only that file."""
    await git(root, "rev-parse", "--is-inside-work-tree")
    await asyncio.to_thread(_write_inside, root, relative, content)
    await git(root, "add", "--", relative)
    if not await git(root, "status", "--porcelain", "--", relative):
        return  # unchanged, so there is nothing to commit
    await git(root, *await identity(root), "commit", "-q", "-m", message, "--", relative)


async def require_repository(root: Path) -> None:
    """Say in plain words that a folder is no repository, instead of git's own message."""
    try:
        await git(root, "rev-parse", "--is-inside-work-tree")
    except AppError as exc:
        if "not a git repository" not in exc.message:
            raise
        raise AppError(
            "not_a_repository",
            "Specs are saved as commits, and this workspace is not a git repository. "
            "Run git init in its folder, then try again.",
        ) from exc


async def identity(root: Path) -> tuple[str, ...]:
    """Arguments naming AgentForge as the author where git has nobody configured."""
    try:
        await git(root, "config", "user.email")
    except AppError:
        return ("-c", "user.name=AgentForge", "-c", "user.email=agentforge@localhost")
    return ()


def _write_inside(root: Path, relative: str, content: str) -> None:
    target = root / relative
    # A symlink in the repository must not carry the write outside the workspace.
    if target.is_symlink() or not target.resolve().is_relative_to(root.resolve()):
        raise AppError("unsafe_path", "The spec file would be written outside the workspace.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")


def read_file(root: Path, relative: str) -> str | None:
    target = root / relative
    if target.is_symlink() or not target.is_file():
        return None
    return target.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
