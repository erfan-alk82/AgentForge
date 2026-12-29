"""Which rows erasing deletes, table by table (ADR 0040).

Every table is named here, so a new one fails a test until someone decides what erasing
does to it.
"""

from __future__ import annotations

from typing import Any

from agentforge.identity import DEFAULT_PROJECT_ID

_OWN = "project_id=?"
_OF_RUNS = "run_id IN (SELECT id FROM runs WHERE project_id=?)"
_OF_CHATS = "chat_id IN (SELECT id FROM chats WHERE project_id=?)"
_ITEMS = "(SELECT id FROM memory_items WHERE project_id=?)"
# Settings a project keeps under its own key, and those filed under one of its records.
_PROJECT_SETTINGS = (
    "permissions",
    "pause_policy",
    "github_repos",
    "github_labels",
    "github_labels_seen",
    "default_workflow",
    "default_workspace",
    "retention",
    "deploy",
)
_RECORD_SETTINGS = (
    ("skill_suggestions_dismissed", "workspaces"),
    ("task_runs", "tasks"),
    ("issue_runs", "runs"),
    ("finished_runs", "runs"),
    ("run_marks", "runs"),
    ("acceptance", "specs"),
    ("spec_issue", "specs"),
    ("quick_task", "tasks"),
    ("step_trees", "runs"),
)
_SETTINGS_WHERE = " OR ".join(
    [f"key IN ({', '.join('?' for _ in _PROJECT_SETTINGS)})"]
    + [
        f"key IN (SELECT '{prefix}:' || id FROM {table} WHERE project_id=?)"
        for prefix, table in _RECORD_SETTINGS
    ]
)

# In deletion order: rows found through another table go before it.
PROJECT_ERASES: tuple[tuple[str, str], ...] = (
    ("app_settings", _SETTINGS_WHERE),
    ("chat_messages", _OF_CHATS),
    ("chats", _OWN),
    ("events", _OF_RUNS),
    ("approvals", _OF_RUNS),
    ("run_checkpoints", _OF_RUNS),
    ("run_turns", _OF_RUNS),
    ("routing_records", _OWN),
    ("runs", _OWN),
    ("memory_history", f"item_id IN {_ITEMS}"),
    ("memory_edges", f"src IN {_ITEMS} OR dst IN {_ITEMS}"),
    ("memory_items", _OWN),
    ("ci_watches", _OWN),
    ("deployments", _OWN),
    ("tasks", _OWN),
    ("specs", _OWN),
    ("workflows", _OWN),
    ("workspaces", _OWN),
    ("project_events", _OWN),
)
# Shared by every project, or about people and what they did.
PROJECT_KEEPS = (
    "providers",
    "provider_usage",
    "agents",
    "skills",
    "skill_versions",
    "skill_sources",
    "mcp_servers",
    "users",
    "sessions",
    "projects",  # the project stays, with its settings back to their defaults
    "project_members",
    "audit_log",
)
# Accounts stay so people can still sign in; the audit log is append-only.
INSTALLATION_KEEPS = ("users", "sessions", "audit_log")
# The default project always exists, with whoever belongs to it.
_INSTALLATION_WHERE = {"projects": "id<>?", "project_members": "project_id<>?"}
_SHARED_ERASES = (
    "providers",
    "provider_usage",
    "agents",
    "skills",
    "skill_versions",
    "skill_sources",
    "mcp_servers",
    "project_members",
    "projects",
)
INSTALLATION_ERASES: tuple[str, ...] = (
    *(table for table, _ in PROJECT_ERASES),
    *_SHARED_ERASES,
)


def erase_plan(project_id: str | None) -> list[tuple[str, str, tuple[Any, ...]]]:
    """(table, condition, parameters) for one project, or for everything when None."""
    plan: list[tuple[str, str, tuple[Any, ...]]] = []
    if project_id is None:
        for table in INSTALLATION_ERASES:
            where = _INSTALLATION_WHERE.get(table, "")
            plan.append((table, where, (DEFAULT_PROJECT_ID,) if where else ()))
        return plan
    suffix = "" if project_id == DEFAULT_PROJECT_ID else f":{project_id}"
    for table, where in PROJECT_ERASES:
        if table == "app_settings":
            keys = tuple(f"{key}{suffix}" for key in _PROJECT_SETTINGS)
            params: tuple[Any, ...] = keys + (project_id,) * len(_RECORD_SETTINGS)
        else:
            params = (project_id,) * where.count("?")
        plan.append((table, where, params))
    return plan
