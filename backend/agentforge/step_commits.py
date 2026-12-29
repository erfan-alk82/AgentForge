"""One commit per step, for people who choose it (ADR 0054).

While a task about an issue runs, the files as they are after each finished step are kept
as a git tree. Nothing is committed until the person confirms the finish preview, which
lists the files of every commit: a file written in one step and removed later is in the
history that gets pushed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agentforge.errors import AppError
from agentforge.gitops import git, identity
from agentforge.storage import StorageBackend
from agentforge.task_worktrees import work_tree

SETTING_PREFIX = "step_trees"
MAX_STEPS = 50


async def record(storage: StorageBackend, run_id: str, folder: Path) -> None:
    head = await git(folder, "rev-parse", "HEAD")
    tree, _ = await work_tree(folder)
    steps = await of(storage, run_id)
    steps.append({"head": head, "tree": tree})
    await storage.set_setting(f"{SETTING_PREFIX}:{run_id}", {"steps": steps[-MAX_STEPS:]})


async def of(storage: StorageBackend, run_id: str) -> list[dict[str, Any]]:
    stored = await storage.get_setting(f"{SETTING_PREFIX}:{run_id}")
    return list((stored or {}).get("steps", []))


async def plan(
    folder: Path, recorded: list[dict[str, Any]], message: str
) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """The commits the recorded steps give on top of HEAD: (tree, message, files)."""
    head = await git(folder, "rev-parse", "HEAD")
    before = await git(folder, "rev-parse", "HEAD^{tree}")
    found: list[tuple[str, tuple[str, ...]]] = []
    for step in recorded:
        # Trees made on another commit would undo what was committed since.
        if step["head"] != head or step["tree"] == before:
            continue
        try:
            names = await git(folder, "diff-tree", "-r", "--name-only", before, step["tree"])
        except AppError:
            continue  # git has cleaned the tree away
        found.append((step["tree"], tuple(names.splitlines())))
        before = step["tree"]
    total = len(found)
    return tuple(
        (tree, f"{message} (step {i}/{total})", files)
        for i, (tree, files) in enumerate(found, start=1)
    )


async def commit(folder: Path, tree: str, message: str) -> None:
    args = (*await identity(folder), "commit-tree", tree, "-p", "HEAD", "-m", message)
    await git(folder, "update-ref", "HEAD", await git(folder, *args))
