"""Delete everything (#27, ADR 0040): one project's data, or the whole installation's.

What goes is listed table by table in `erase_plan`. Folders, repositories, backups and the
audit log are never touched.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from pydantic import BaseModel, Field

from agentforge import projectmem
from agentforge.agents_service import AgentService
from agentforge.errors import AppError
from agentforge.identity import (
    DEFAULT_PROJECT_ID,
    LOCAL_PRINCIPAL,
    ProjectScope,
    current_principal,
    current_scope,
    project_for_new_rows,
)
from agentforge.mcp_service import McpService
from agentforge.memory import MemoryService
from agentforge.models import AuditEntry, ProjectRecord, utcnow
from agentforge.storage_contract import StorageBackend
from agentforge.workflow_service import WorkflowService
from agentforge.workspace_service import WorkspaceService

logger = logging.getLogger(__name__)

Scope = Literal["project", "installation"]
INSTALLATION_NAME = "AgentForge"

REMAINS_ALWAYS = (
    "The audit log: it is append-only, and records who did what, including the command or "
    "file of an agent’s actions.",
    "Backups made earlier, which still hold what you delete now.",
    "Workspace folders and repositories, with their files, branches and projectmem data.",
    "The tasks’ own copies of a project in the data folder, with work not merged yet.",
    "Files and copies of the project on device runners.",
)
REMAINS_PROJECT = (
    "The project itself and its members, and what all projects share: providers and their "
    "keys, agents, skills, MCP servers and connected GitHub accounts.",
    "Usage and cost totals per provider.",
)
REMAINS_INSTALLATION = (
    "User accounts and sign-ins, so people can still sign in.",
    "The encryption key and other files in the data folder.",
)


class ErasePreview(BaseModel):
    scope: Scope
    # What has to be typed to confirm.
    confirm: str
    # Rows that would be deleted, by table.
    counts: dict[str, int] = Field(default_factory=dict)
    running: int = 0
    remains: list[str] = Field(default_factory=list)


class EraseService:
    def __init__(
        self,
        storage: StorageBackend,
        memory: MemoryService,
        workspaces: WorkspaceService,
        agents: AgentService,
        workflows: WorkflowService,
        mcp: McpService,
        *,
        projectmem_auto: bool,
    ) -> None:
        self._storage = storage
        self._memory = memory
        self._workspaces = workspaces
        self._agents = agents
        self._workflows = workflows
        self._mcp = mcp
        self._projectmem_auto = projectmem_auto
        self._lock = asyncio.Lock()

    async def preview(self, scope: Scope) -> ErasePreview:
        project = await self._target(scope)
        project_id = None if scope == "installation" else project.id
        counts, running = await self._storage.erase_counts(project_id)
        extra = REMAINS_INSTALLATION if scope == "installation" else REMAINS_PROJECT
        return ErasePreview(
            scope=scope,
            confirm=INSTALLATION_NAME if scope == "installation" else project.name,
            counts=counts,
            running=running,
            remains=[*REMAINS_ALWAYS, *extra],
        )

    async def erase(self, scope: Scope, confirm: str, *, busy: bool = False) -> dict[str, int]:
        """Delete after checking the typed name. `busy`: a task is still working."""
        async with self._lock:
            project = await self._target(scope)
            everything = scope == "installation"
            name = INSTALLATION_NAME if everything else project.name
            if confirm != name:
                raise AppError("erase_unconfirmed", f"Type “{name}” exactly to confirm.")
            if busy:
                raise AppError("erase_busy", "Wait for running tasks to finish, or cancel them.")
            principal = current_principal.get() or LOCAL_PRINCIPAL
            entry = AuditEntry(
                at=utcnow(),
                actor_id=principal.user_id,
                actor=principal.name,
                project_id=project.id,
                method="POST",
                path="/api/v1/data/erase",
                status=200,
                action="data.erase",
                detail="the whole installation" if everything else f"project {project.name}",
            )
            fresh = ProjectRecord(id=project.id, name=project.name, created_at=project.created_at)
            counts = await self._storage.erase_data(
                None if everything else project.id, fresh=fresh, audit=entry
            )
            # Recall reads from memory: nothing erased may stay there.
            self._memory.forget_cached()
            if everything or project.id == DEFAULT_PROJECT_ID:
                await self._restore_defaults()
        return counts

    async def _target(self, scope: Scope) -> ProjectRecord:
        """The project being erased; for the installation, the default project."""
        if scope == "installation":
            access = current_scope.get()
            if access is not None and not access.is_admin:
                raise AppError("forbidden", "Only an admin can erase the installation.", 403)
        wanted = DEFAULT_PROJECT_ID if scope == "installation" else project_for_new_rows()
        project = await self._storage.get_project(wanted)
        if project is None:
            raise AppError("project_not_found", "Project not found.", 404)
        return project

    async def _restore_defaults(self) -> None:
        """What a new install starts with, as at startup."""
        token = current_scope.set(ProjectScope(DEFAULT_PROJECT_ID, "owner", True))
        try:
            await self._workspaces.ensure_default()
            await self._agents.ensure_defaults()
            await self._workflows.ensure_default()
            if self._projectmem_auto:
                await projectmem.ensure_default(self._mcp, self._storage)
        except Exception:  # the data is already gone; a restart sets the defaults up again
            logger.exception("Could not restore the defaults after erasing")
        finally:
            current_scope.reset(token)
