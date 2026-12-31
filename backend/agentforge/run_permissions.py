"""Resolve the current project's policy before constructing a crew."""

from agentforge.agent.permissions import strictest
from agentforge.identity import current_scope, project_for_new_rows, scoped_key
from agentforge.models import Permissions
from agentforge.storage_contract import StorageBackend

SETTING = "permissions"


async def defaults(storage: StorageBackend) -> Permissions:
    stored = await storage.get_setting(scoped_key(SETTING))
    return Permissions.model_validate(stored) if isinstance(stored, dict) else Permissions()


async def resolve(storage: StorageBackend, requested: Permissions | None) -> Permissions:
    """Keep explicit task choices and saved snapshots within current project limits."""
    scope = current_scope.get()
    if requested is None:
        policy = await defaults(storage)
    elif scope is not None and not scope.at_least("owner"):
        policy = strictest(requested, await defaults(storage))
    else:
        policy = requested
    project = await storage.get_project(project_for_new_rows())
    if project and project.product_owner_agent_id and project.po_ask_level == "ask_first":
        return strictest(policy, Permissions())
    return policy
