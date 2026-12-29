"""Saved workspaces and a directory browser bounded by the allowed roots.

A workspace is a named folder the agent may work in. When workspace roots are
configured (always in Docker: /workspaces), every workspace, run and browse
request must stay inside them. Browsing lists directories only, never files.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from agentforge.agent.workspace import WorkspaceError, validate_workspace_root
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.identity import DEFAULT_PROJECT_ID, current_project, current_scope, scoped_key
from agentforge.models import WorkspaceRecord, utcnow
from agentforge.storage_contract import StorageBackend

DEFAULT_WORKSPACE_NAME = "Default"
DEFAULT_SETTING = "default_workspace"
CLONE_TIMEOUT_S = 300.0
FOLDER_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
MAX_BROWSE_ENTRIES = 500
HIDDEN_PREFIX = "."


@dataclass(frozen=True)
class DirectoryEntry:
    name: str
    path: str


@dataclass(frozen=True)
class DirectoryListing:
    path: str
    parent: str | None
    directories: tuple[DirectoryEntry, ...]
    truncated: bool


class WorkspaceService:
    def __init__(
        self, storage: StorageBackend, default_root: Path, roots: tuple[Path, ...]
    ) -> None:
        self._storage = storage
        self._default_root = default_root
        self._roots = tuple(root.resolve() for root in roots)

    @property
    def roots(self) -> tuple[Path, ...]:
        return self._roots

    async def ensure_default(self) -> WorkspaceRecord:
        """Make sure the default workspace exists on disk and in the list."""
        path = await self.resolve_path(str(self._default_root.resolve()), create=True)
        existing = await self._storage.find_workspace_by_path(str(path))
        if existing is not None:
            return existing
        return await self._add(DEFAULT_WORKSPACE_NAME, path)

    async def list(self) -> list[WorkspaceRecord]:
        return await self._storage.list_workspaces()

    async def default(self) -> WorkspaceRecord:
        """The workspace used when a task names none: the user's choice, else the built-in one."""
        chosen = await self._storage.get_setting(scoped_key(DEFAULT_SETTING))
        record = await self._storage.get_workspace(chosen) if isinstance(chosen, str) else None
        if record is not None:
            return record
        if current_project() in (None, DEFAULT_PROJECT_ID):
            return await self.ensure_default()
        # The built-in folder belongs to the default project; others use their own.
        own = await self._storage.list_workspaces()
        if not own:
            raise AppError("no_workspace", "This project has no workspace yet.")
        return own[0]

    async def set_default(self, workspace_id: str) -> WorkspaceRecord:
        record = await self.get(workspace_id)
        await self._storage.set_setting(scoped_key(DEFAULT_SETTING), record.id)
        return record

    async def clone(
        self,
        repo: str,
        parent: str,
        folder: str,
        name: str,
        git_env: dict[str, str] | None,
        web_url: str = "https://github.com",
    ) -> WorkspaceRecord:
        """Clone a GitHub repository into `parent/folder` and save it as a workspace."""
        if not FOLDER_NAME.match(folder) or folder in {".", ".."}:
            raise AppError("invalid_folder", "Use letters, digits, dots, dashes or underscores.")
        base = await self.resolve_path(parent)
        target = base / folder
        if target.exists():
            raise ConflictError("folder_exists", f"{target} already exists.")
        if shutil.which("git") is None:
            raise AppError("git_missing", "Git is not installed on this computer.")
        await self._check_no_overlap(target.resolve())
        url = f"{web_url}/{repo}.git"
        error = await asyncio.to_thread(_git_clone, url, target, git_env or {})
        if error:
            raise AppError("clone_failed", error)
        return await self._add(name, target.resolve())

    async def get(self, workspace_id: str) -> WorkspaceRecord:
        record = await self._storage.get_workspace(workspace_id)
        if record is None:
            raise NotFoundError("workspace_not_found", "Workspace not found.")
        return record

    async def create(self, name: str, raw_path: str, *, create_folder: bool) -> WorkspaceRecord:
        path = await self.resolve_path(raw_path, create=create_folder)
        if await self._storage.find_workspace_by_path(str(path)) is not None:
            raise ConflictError("workspace_exists", "That folder is already a workspace.")
        await self._check_no_overlap(path)
        return await self._add(name, path)

    async def rename(self, workspace_id: str, name: str) -> WorkspaceRecord:
        record = await self.get(workspace_id)
        await self._storage.rename_workspace(workspace_id, name)
        return record.model_copy(update={"name": name})

    async def delete(self, workspace_id: str) -> None:
        """Forget a workspace. Files on disk are never touched."""
        record = await self.get(workspace_id)
        in_default = current_project() in (None, DEFAULT_PROJECT_ID)
        if in_default and record.id == (await self.default()).id:
            raise ConflictError("workspace_default", "The default workspace cannot be removed.")
        await self._storage.delete_workspace(workspace_id)

    async def mark_used(self, workspace_id: str) -> None:
        await self._storage.touch_workspace(workspace_id)

    async def resolve_path(self, raw_path: str, *, create: bool = False) -> Path:
        """Validate a folder for agent use: absolute, existing, inside the roots."""
        try:
            return await asyncio.to_thread(self._validate, raw_path, create)
        except WorkspaceError as exc:
            raise AppError("invalid_workspace", str(exc)) from exc

    async def resolve_for_run(
        self, workspace_id: str | None, raw_path: str | None
    ) -> tuple[Path, WorkspaceRecord | None]:
        """Pick a run's folder: a saved workspace, an explicit path, or the default."""
        if workspace_id:
            record = await self.get(workspace_id)
            return await self.resolve_path(record.path), record
        if raw_path:
            path = await self.resolve_path(raw_path)
            record = await self._storage.find_workspace_by_path(str(path))
            await self._check_may_use(path, record)
            return path, record
        record = await self.default()
        return await self.resolve_path(record.path), record

    async def browse(self, raw_path: str | None) -> DirectoryListing:
        return await asyncio.to_thread(self._browse, raw_path)

    # -- internals ------------------------------------------------------------

    async def _check_no_overlap(self, path: Path) -> None:
        """Two projects never share files: no folder inside, or around, another project's."""
        project = current_project()
        for raw, owner in await self._storage.workspace_folders():
            other = Path(raw)
            overlaps = path.is_relative_to(other) or other.is_relative_to(path)
            if project is not None and owner != project and overlaps:
                raise ConflictError(
                    "workspace_overlap", "That folder overlaps a workspace of another project."
                )

    async def _check_may_use(self, path: Path, record: WorkspaceRecord | None) -> None:
        """A run's folder given as a path: administrators may name any that isn't another
        project's; everyone else only a workspace of this project."""
        scope = current_scope.get()
        if scope is None:
            return
        mine = record is not None and await self._storage.get_workspace(record.id) is not None
        if mine:
            return
        if not scope.is_admin:
            raise AppError(
                "workspace_required", "Choose a workspace of this project.", status_code=403
            )
        await self._check_no_overlap(path)

    async def _add(self, name: str, path: Path) -> WorkspaceRecord:
        record = WorkspaceRecord(
            id=uuid.uuid4().hex, name=name, path=str(path), created_at=utcnow()
        )
        return await self._storage.add_workspace(record)

    def _validate(self, raw_path: str, create: bool) -> Path:
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            raise WorkspaceError("Workspace must be an absolute path.")
        # Check the roots before creating anything on disk.
        self._check_inside_roots(candidate.resolve())
        return validate_workspace_root(str(candidate.resolve()), create=create)

    def _check_inside_roots(self, path: Path) -> None:
        if not self._roots:
            return
        if not any(path == root or path.is_relative_to(root) for root in self._roots):
            allowed = ", ".join(str(root) for root in self._roots)
            raise WorkspaceError(f"Workspaces must be inside: {allowed}.")

    def _browse(self, raw_path: str | None) -> DirectoryListing:
        directory = self._browse_start(raw_path)
        try:
            children = sorted(
                (entry for entry in directory.iterdir() if _is_visible_dir(entry)),
                key=lambda entry: entry.name.lower(),
            )
        except OSError as exc:
            raise AppError("browse_failed", f"Cannot list this folder: {exc.strerror}") from exc
        entries = tuple(
            DirectoryEntry(child.name, str(child)) for child in children[:MAX_BROWSE_ENTRIES]
        )
        return DirectoryListing(
            path=str(directory),
            parent=self._browsable_parent(directory),
            directories=entries,
            truncated=len(children) > MAX_BROWSE_ENTRIES,
        )

    def _browse_start(self, raw_path: str | None) -> Path:
        if not raw_path:
            return self._roots[0] if self._roots else Path.home().resolve()
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            raise AppError("invalid_path", "Use an absolute folder path.")
        path = path.resolve()
        try:
            self._check_inside_roots(path)
        except WorkspaceError as exc:
            raise AppError("outside_roots", str(exc), status_code=403) from exc
        if not path.is_dir():
            raise AppError("invalid_path", "That folder does not exist.", status_code=404)
        return path

    def _browsable_parent(self, directory: Path) -> str | None:
        parent = directory.parent
        if parent == directory or directory in self._roots:
            return None
        return str(parent)


def _git_clone(url: str, target: Path, git_env: dict[str, str]) -> str | None:
    """Run `git clone`; return an error message (without secrets) or None."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", **git_env}
    try:
        done = subprocess.run(
            ["git", "clone", "--quiet", url, str(target)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=CLONE_TIMEOUT_S,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        shutil.rmtree(target, ignore_errors=True)
        return "Cloning took too long and was stopped."
    except OSError as exc:
        return f"Could not run git: {exc.strerror or exc}"
    if done.returncode != 0:
        shutil.rmtree(target, ignore_errors=True)
        detail = (done.stderr.strip().splitlines() or ["unknown error"])[-1]
        return f"git clone failed: {detail[:300]}"
    return None


def _is_visible_dir(entry: Path) -> bool:
    try:
        is_dir = entry.is_dir() and not entry.is_symlink()
    except OSError:
        return False
    return is_dir and not entry.name.startswith(HIDDEN_PREFIX)
