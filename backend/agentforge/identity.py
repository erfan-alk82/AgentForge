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
