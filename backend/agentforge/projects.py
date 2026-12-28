"""Projects, roles and the audit log (#70, ADR 0017).

A project owns its runs, chats, workflows, workspaces and memory. Which project a request
works in, and what the caller may do there, is decided here and nowhere in the routes.
"""

from __future__ import annotations

import uuid

from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.identity import (
    DEFAULT_PROJECT_ID,
    ROLES,
    Principal,
    ProjectScope,
    session_user,
)
from agentforge.models import (
    AuditEntry,
    CommandRule,
    MemberRecord,
    PrGranularity,
    ProjectRecord,
    RunRecord,
    utcnow,
)
from agentforge.storage_contract import StorageBackend

DEFAULT_PROJECT_NAME = "Default"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Unsafe requests by path prefix; the first match wins and anything else needs an admin.
_WRITE_ROLES = (
    ("/api/v1/runs", "member"),
    ("/api/v1/approvals", "member"),
    ("/api/v1/chats", "member"),
    ("/api/v1/memory", "member"),
    ("/api/v1/workflows", "member"),
    ("/api/v1/provider-health", "member"),
    # Members keep their own keys; the services refuse to change anyone else's (ADR 0018).
    ("/api/v1/providers", "member"),
    ("/api/v1/integrations", "member"),
    ("/api/v1/runners", "member"),
    ("/api/v1/specs", "member"),
    ("/api/v1/tasks", "member"),
    ("/api/v1/settings", "owner"),
    ("/api/v1/data", "owner"),
)
# Any signed-in user; these check the project in their own path.
_OPEN_PREFIXES = ("/api/v1/auth/", "/api/v1/projects")
_OPEN_READS = frozenset({"/api/v1/status", "/api/v1/tools"})


def required_role(method: str, path: str) -> str | None:
    """The role a request needs in its project. None: being signed in is enough."""
    if path.startswith(_OPEN_PREFIXES):
        return None
    if method in SAFE_METHODS:
        # Browsing shows the server's folders, whichever project asks.
        if path == "/api/v1/workspaces/browse":
            return "admin"
        if path in _OPEN_READS:
            return None
        # Backups hold the whole installation.
        if path == "/api/v1/backups":
            return "admin"
        # The audit log, and exports, which hold everything in the project, are for owners.
        owner_only = path == "/api/v1/audit" or path.startswith(("/api/v1/audit/", "/api/v1/data/"))
        return "owner" if owner_only else "viewer"
    if path.startswith("/api/v1/workspaces/"):
        # Cloning picks a server folder; the rest changes a workspace the project has.
        return "admin" if path.endswith("/clone") else "owner"
    for prefix, role in _WRITE_ROLES:
        if path == prefix or path.startswith(prefix + "/"):
            return role
    return "admin"


class ProjectService:
    def __init__(self, storage: StorageBackend) -> None:
        self._storage = storage

    async def startup(self) -> None:
        if await self._storage.get_project(DEFAULT_PROJECT_ID) is None:
            await self._storage.save_project(
                ProjectRecord(id=DEFAULT_PROJECT_ID, name=DEFAULT_PROJECT_NAME, created_at=utcnow())
            )

    async def scope_for(
        self, principal: Principal, requested: str, *, explicit: bool
    ) -> ProjectScope:
        """The requested project if the caller may see it, else their first one.

        An explicit choice (the header) they may not see is refused rather than swapped.
        """
        roles = await self.roles_of(principal)
        if requested in roles:
            chosen = requested
        elif explicit and requested:
            raise AppError("project_forbidden", "You are not in that project.", status_code=403)
        elif DEFAULT_PROJECT_ID in roles:
            chosen = DEFAULT_PROJECT_ID
        else:
            chosen = next(iter(roles), "")
        return ProjectScope(chosen, roles.get(chosen), principal.is_admin)

    async def roles_of(self, principal: Principal) -> dict[str, str]:
        """Every project the caller may see, oldest first, with their role there."""
        projects = await self._storage.list_projects()
        if principal.is_admin:
            return {p.id: "owner" for p in projects}
        member_of = await self._storage.memberships(principal.user_id)
        return {p.id: member_of[p.id] for p in projects if p.id in member_of}

    async def list_for(self, principal: Principal) -> list[tuple[ProjectRecord, str]]:
        roles = await self.roles_of(principal)
        return [(p, roles[p.id]) for p in await self._storage.list_projects() if p.id in roles]

    async def create(self, name: str) -> ProjectRecord:
        name = await self._free_name(name)
        project = ProjectRecord(id=uuid.uuid4().hex, name=name, created_at=utcnow())
        await self._storage.save_project(project)
        return project

    async def rename(self, project_id: str, name: str) -> ProjectRecord:
        project = await self._require(project_id)
        renamed = project.model_copy(update={"name": await self._free_name(name, project_id)})
        await self._storage.save_project(renamed)
        return renamed

    async def require_role(self, principal: Principal, project_id: str, role: str) -> ProjectRecord:
        roles = await self.roles_of(principal)
        held = roles.get(project_id)
        if held is None:
            raise NotFoundError("project_not_found", "Project not found.")
        if ROLES.index(held) < ROLES.index(role):
            raise AppError("forbidden", f"This needs the {role} role.", status_code=403)
        return await self._require(project_id)

    async def set_share_transcripts(self, project_id: str, share: bool) -> ProjectRecord:
        project = await self._require(project_id)
        changed = project.model_copy(update={"share_transcripts": share})
        await self._storage.save_project(changed)
        return changed

    async def set_product_owner(
        self, project_id: str, settings: dict[str, str | None]
    ) -> ProjectRecord:
        project = await self._require(project_id)
        changed = project.model_copy(update=settings)
        if changed.product_owner_agent_id:
            if await self._storage.get_agent(changed.product_owner_agent_id) is None:
                raise NotFoundError("agent_not_found", "Agent not found.")
        await self._storage.save_project(changed)
        return changed

    async def set_tiers(self, project_id: str, mapping: dict[str, str]) -> ProjectRecord:
        project = await self._require(project_id)
        changed = project.model_copy(update={"tier_providers": mapping})
        await self._storage.save_project(changed)
        return changed

    async def set_command_rules(self, project_id: str, rules: list[CommandRule]) -> ProjectRecord:
        project = await self._require(project_id)
        changed = project.model_copy(update={"command_rules": rules})
        await self._storage.save_project(changed)
        return changed

    async def set_checks(self, project_id: str, commands: dict[str, str]) -> ProjectRecord:
        project = await self._require(project_id)
        changed = project.model_copy(update={k: v.strip() for k, v in commands.items()})
        await self._storage.save_project(changed)
        return changed

    async def set_pr_granularity(
        self, project_id: str, granularity: PrGranularity
    ) -> ProjectRecord:
        project = await self._require(project_id)
        changed = project.model_copy(update={"pr_granularity": granularity})
        await self._storage.save_project(changed)
        return changed

    async def set_ci_fix_attempts(self, project_id: str, attempts: int) -> ProjectRecord:
        project = await self._require(project_id)
        changed = project.model_copy(update={"ci_fix_attempts": attempts})
        await self._storage.save_project(changed)
        return changed

    async def set_merge_policy(self, project_id: str, changes: dict[str, object]) -> ProjectRecord:
        project = await self._require(project_id)
        changed = project.model_copy(update=changes)
        await self._storage.save_project(changed)
        return changed

    async def sees_transcript(self, run: RunRecord) -> bool:
        """Whether the caller reads the whole timeline of a task, or only its progress."""
        user = session_user()
        if user is None or run.created_by in (None, user.name):
            return True
        project = await self._storage.get_project(run.project_id)
        return project is not None and project.share_transcripts

    async def members(self, project_id: str) -> list[MemberRecord]:
        return await self._storage.list_members(project_id)

    async def set_member(self, project_id: str, user_name: str, role: str) -> None:
        if role not in ROLES:
            raise AppError("invalid_role", f"A role is one of {', '.join(ROLES)}.")
        user = await self._storage.get_user_by_name(user_name)
        if user is None:
            raise NotFoundError("user_not_found", "There is no user with that name.")
        await self._storage.set_member(project_id, user.id, role)

    async def remove_member(self, project_id: str, user_id: str) -> None:
        await self._storage.remove_member(project_id, user_id)

    async def audit(
        self, principal: Principal, project_id: str, method: str, path: str, status: int
    ) -> None:
        await self._storage.add_audit(
            AuditEntry(
                at=utcnow(),
                actor_id=principal.user_id,
                actor=principal.name,
                project_id=project_id,
                method=method,
                path=path,
                status=status,
            )
        )

    async def _require(self, project_id: str) -> ProjectRecord:
        project = await self._storage.get_project(project_id)
        if project is None:
            raise NotFoundError("project_not_found", "Project not found.")
        return project

    async def _free_name(self, name: str, project_id: str = "") -> str:
        name = name.strip()
        if not name or len(name) > 80:
            raise AppError("invalid_name", "A project name has 1 to 80 characters.")
        for other in await self._storage.list_projects():
            if other.name.casefold() == name.casefold() and other.id != project_id:
                raise ConflictError("project_exists", f"There is already a project called {name}.")
        return name
