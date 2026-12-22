"""Who the current request (or the task it started) is acting for.

The authentication middleware sets this; code that must record or check an actor reads it.
It is a context variable, so a task created while handling a request keeps that request's
actor, and code running outside a request (startup, the CLI) has none.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass

# The single implicit user of local mode.
LOCAL_USER_ID = "local"


@dataclass(frozen=True)
class Principal:
    user_id: str
    name: str
    is_admin: bool = False
    # "local" (the per-launch token) or "session" (a signed-in user).
    kind: str = "session"


LOCAL_PRINCIPAL = Principal(LOCAL_USER_ID, "local", is_admin=True, kind="local")

current_principal: ContextVar[Principal | None] = ContextVar("current_principal", default=None)


DEFAULT_PROJECT_ID = "default"
# From least to most; a role includes everything the ones before it may do.
ROLES = ("viewer", "member", "owner")


@dataclass(frozen=True)
class ProjectScope:
    """The project a request works in. `project_id` is empty when the caller has none."""

    project_id: str
    role: str | None
    is_admin: bool = False

    def at_least(self, role: str) -> bool:
        if self.is_admin:
            return True
        if role == "admin" or self.role is None:
            return False
        return ROLES.index(self.role) >= ROLES.index(role)


# None outside a request (startup, the CLI): storage then sees every project.
current_scope: ContextVar[ProjectScope | None] = ContextVar("current_scope", default=None)


def current_project() -> str | None:
    scope = current_scope.get()
    return None if scope is None else scope.project_id


def project_for_new_rows() -> str:
    return current_project() or DEFAULT_PROJECT_ID


def actor_name() -> str | None:
    principal = current_principal.get()
    return None if principal is None else principal.name


def scoped_key(key: str) -> str:
    """A setting's key in the current project. The default project keeps the plain key."""
    project = current_project()
    return key if project in (None, DEFAULT_PROJECT_ID) else f"{key}:{project}"


def session_user() -> Principal | None:
    """The signed-in user, when the caller is one. None in local mode and outside requests."""
    principal = current_principal.get()
    return principal if principal is not None and principal.kind == "session" else None


def may_change_owned(owner_id: str | None) -> bool:
    """Whether the caller may change, or share, something with this owner (ADR 0018)."""
    user = session_user()
    if user is None or owner_id == user.user_id:
        return True
    return user.is_admin and owner_id in (None, LOCAL_USER_ID)


def may_use_owned(owner_id: str | None, shared_projects: list[str]) -> bool:
    return may_change_owned(owner_id) or current_project() in shared_projects
