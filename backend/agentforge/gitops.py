"""The few git commands the product-owner flow needs, with the repository's hooks off."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from agentforge.errors import AppError

GIT_TIMEOUT_S = 60.0
# A path that doesn't exist: looking after a folder must not run what its hooks ask for.
_SAFE = ("-c", "core.hooksPath=.agentforge-no-hooks", "-c", "core.fsmonitor=false")


async def git(root: Path, *args: str) -> str:
    """Run one git command in `root` and return its output."""
    return await asyncio.to_thread(_git, root, args)


def _git(root: Path, args: tuple[str, ...]) -> str:
    try:
        done = subprocess.run(
            ["git", *_SAFE, "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AppError("git_failed", "Could not run git in this workspace.") from exc
    if done.returncode != 0:
        detail = (done.stderr.strip().splitlines() or ["unknown error"])[-1]
        raise AppError("git_failed", f"git {args[0]} failed: {detail[:300]}")
    return done.stdout.strip()
