"""The database schema, written once for SQLite and PostgreSQL (ADR 0015).

Two tokens stand in for the few types the databases spell differently. Everything else is the
subset both accept. Booleans are 0/1 integers, timestamps are ISO text and JSON is text.
"""

from __future__ import annotations

from agentforge.database import POSTGRESQL, SQLITE, Transaction

TABLES = """
CREATE TABLE IF NOT EXISTS providers (
    owner_id TEXT,
    shared_projects TEXT NOT NULL DEFAULT '[]',
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    base_url TEXT NOT NULL,
    model TEXT NOT NULL,
    api_key TEXT,
    created_at TEXT NOT NULL,
    capabilities TEXT NOT NULL DEFAULT '{}',
    limits TEXT NOT NULL DEFAULT '{}',
    fallback_provider_id TEXT
);
CREATE TABLE IF NOT EXISTS provider_usage (
    provider_id TEXT NOT NULL,
    day TEXT NOT NULL,
    requests INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost @FLOAT@ NOT NULL DEFAULT 0,
    PRIMARY KEY (provider_id, day)
);
CREATE TABLE IF NOT EXISTS runs (
    runner_id TEXT,
    project_id TEXT NOT NULL DEFAULT 'default',
    created_by TEXT,
    id TEXT PRIMARY KEY,
    task TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    workspace TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    error TEXT,
    error_code TEXT,
    paused TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'single',
    agents TEXT NOT NULL DEFAULT '[]',
    parent_run_id TEXT,
    context_run_ids TEXT NOT NULL DEFAULT '[]',
    workflow_id TEXT,
    workflow_name TEXT,
    skills TEXT NOT NULL DEFAULT '[]',
    files TEXT NOT NULL DEFAULT '[]',
    permissions TEXT NOT NULL DEFAULT '{}',
    edges TEXT NOT NULL DEFAULT '[]'
);
-- Where a team run is, so it can resume after a restart (agent/graph.py, ADR 0013).
CREATE TABLE IF NOT EXISTS run_checkpoints (
    run_id TEXT PRIMARY KEY,
    setup TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);
-- The conversation of an agent's unfinished turn (agent/turns.py, ADR 0050).
CREATE TABLE IF NOT EXISTS run_turns (
    run_id TEXT NOT NULL,
    node TEXT NOT NULL,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, node)
);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    type TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
CREATE TABLE IF NOT EXISTS approvals (
    decided_by TEXT,
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    arguments TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    provider_id TEXT,
    instructions TEXT NOT NULL DEFAULT '',
    tools TEXT NOT NULL DEFAULT '[]',
    max_steps INTEGER NOT NULL DEFAULT 25,
    created_at TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    skills TEXT NOT NULL DEFAULT '[]',
    requirements TEXT NOT NULL DEFAULT '{}',
    params TEXT NOT NULL DEFAULT '{}',
    fallback_provider_ids TEXT NOT NULL DEFAULT '[]',
    tier TEXT NOT NULL DEFAULT 'default'
);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflows (
    project_id TEXT NOT NULL DEFAULT 'default',
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    nodes TEXT NOT NULL DEFAULT '[]',
    edges TEXT NOT NULL DEFAULT '[]',
    delegation INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS skills (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    body TEXT NOT NULL,
    source TEXT NOT NULL,
    source_url TEXT,
    installed_at TEXT NOT NULL,
    source_ref TEXT,
    author TEXT,
    license TEXT,
    pinned INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS skill_versions (
    id @AUTOID@,
    skill_id TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS skill_versions_by_skill ON skill_versions (skill_id, id);
CREATE TABLE IF NOT EXISTS skill_sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    location TEXT NOT NULL,
    ref TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    project_id TEXT NOT NULL DEFAULT 'default',
    created_by TEXT,
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_chat ON chat_messages(chat_id, created_at);
CREATE TABLE IF NOT EXISTS mcp_servers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    command TEXT NOT NULL,
    args TEXT NOT NULL DEFAULT '[]',
    env TEXT NOT NULL DEFAULT '{}',
    enabled INTEGER NOT NULL DEFAULT 1,
    tools TEXT NOT NULL DEFAULT '[]',
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    record_outcomes INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS workspaces (
    project_id TEXT NOT NULL DEFAULT 'default',
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_used_at TEXT
);
CREATE TABLE IF NOT EXISTS memory_items (
    project_id TEXT NOT NULL DEFAULT 'default',
    id TEXT PRIMARY KEY,
    workspace TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    paths TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL,
    confidence @FLOAT@ NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    shared INTEGER NOT NULL DEFAULT 0,
    author TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS memory_items_workspace ON memory_items (workspace, status);
CREATE TABLE IF NOT EXISTS memory_edges (
    id TEXT PRIMARY KEY,
    workspace TEXT NOT NULL,
    src TEXT NOT NULL,
    dst TEXT NOT NULL,
    kind TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (src, dst, kind)
);
CREATE INDEX IF NOT EXISTS memory_edges_workspace ON memory_edges (workspace);
CREATE TABLE IF NOT EXISTS memory_history (
    id @AUTOID@,
    item_id TEXT NOT NULL,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    before TEXT,
    after TEXT
);
CREATE INDEX IF NOT EXISTS memory_history_item ON memory_history (item_id, id);
-- People who sign in, and their sessions (auth.py, ADR 0016).
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    disabled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
    share_transcripts INTEGER NOT NULL DEFAULT 0,
    product_owner_agent_id TEXT,
    po_instructions TEXT NOT NULL DEFAULT '',
    po_model_tier TEXT NOT NULL DEFAULT 'default',
    po_ask_level TEXT NOT NULL DEFAULT 'ask_when_unclear',
    tier_providers TEXT NOT NULL DEFAULT '{}',
    test_command TEXT NOT NULL DEFAULT '',
    lint_command TEXT NOT NULL DEFAULT '',
    pr_granularity TEXT NOT NULL DEFAULT 'task',
    command_rules TEXT NOT NULL DEFAULT '[]',
    ci_fix_attempts INTEGER NOT NULL DEFAULT 0,
    merge_policy TEXT NOT NULL DEFAULT 'manual',
    protected_paths TEXT NOT NULL DEFAULT '[]',
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS specs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    request TEXT NOT NULL,
    workspace TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    status TEXT NOT NULL,
    rounds TEXT NOT NULL DEFAULT '[]',
    prototype_branch TEXT,
    prototype_run_id TEXT,
    feedback TEXT NOT NULL DEFAULT '[]',
    draft TEXT,
    path TEXT,
    body TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 0,
    approved_hash TEXT,
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    project_id TEXT NOT NULL DEFAULT 'default',
    created_by TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    spec_id TEXT NOT NULL,
    status TEXT NOT NULL,
    depends_on TEXT NOT NULL DEFAULT '[]',
    agent_id TEXT,
    tier TEXT NOT NULL DEFAULT 'default',
    tier_reason TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT '',
    files TEXT NOT NULL DEFAULT '[]',
    branch TEXT NOT NULL DEFAULT '',
    worktree TEXT NOT NULL DEFAULT '',
    runner_id TEXT,
    run_id TEXT,
    pr_url TEXT NOT NULL DEFAULT '',
    claimed_by TEXT,
    lease_until TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    project_id TEXT NOT NULL DEFAULT 'default',
    created_by TEXT
);
CREATE TABLE IF NOT EXISTS ci_watches (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    repo TEXT NOT NULL,
    number INTEGER NOT NULL,
    url TEXT NOT NULL,
    branch TEXT NOT NULL,
    head_sha TEXT NOT NULL,
    status TEXT NOT NULL,
    outcome TEXT NOT NULL,
    checks TEXT NOT NULL DEFAULT '[]',
    detail TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    fix_run_id TEXT,
    since TEXT NOT NULL,
    next_check_at TEXT NOT NULL,
    interval_s INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS routing_records (
    run_id TEXT NOT NULL,
    tier TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    worker INTEGER NOT NULL,
    project_id TEXT NOT NULL DEFAULT 'default',
    kind TEXT NOT NULL DEFAULT '',
    provider_name TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost @FLOAT@,
    attempts INTEGER NOT NULL DEFAULT 0,
    passed INTEGER NOT NULL,
    checked INTEGER NOT NULL,
    run_completed INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, tier, provider_id, worker)
);
CREATE INDEX IF NOT EXISTS routing_records_project ON routing_records (project_id, created_at);
CREATE TABLE IF NOT EXISTS project_events (
    project_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    kind TEXT NOT NULL,
    ref_id TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (project_id, seq)
);
CREATE TABLE IF NOT EXISTS project_members (
    project_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    PRIMARY KEY (project_id, user_id)
);
CREATE TABLE IF NOT EXISTS audit_log (
    id @AUTOID@,
    at TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    project_id TEXT NOT NULL,
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    status INTEGER NOT NULL,
    run_id TEXT NOT NULL DEFAULT '',
    agent TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT '',
    approved_by TEXT NOT NULL DEFAULT '',
    outcome TEXT NOT NULL DEFAULT '',
    duration_ms INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS deployments (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    repo TEXT NOT NULL,
    sha TEXT NOT NULL,
    previous_sha TEXT NOT NULL DEFAULT '',
    workspace TEXT NOT NULL,
    command TEXT NOT NULL DEFAULT '',
    webhook INTEGER NOT NULL DEFAULT 0,
    config_digest TEXT NOT NULL,
    output TEXT NOT NULL DEFAULT '',
    requested_by TEXT NOT NULL DEFAULT '',
    approved_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""

# Every table, for tools that copy a whole database (migrate_data.py). A test keeps this in step
# with TABLES.
DATA_TABLES = (
    "providers",
    "provider_usage",
    "runs",
    "run_checkpoints",
    "run_turns",
    "events",
    "approvals",
    "agents",
    "app_settings",
    "workflows",
    "skills",
    "skill_versions",
    "skill_sources",
    "chats",
    "chat_messages",
    "mcp_servers",
    "workspaces",
    "memory_items",
    "memory_edges",
    "memory_history",
    "users",
    "sessions",
    "projects",
    "project_members",
    "project_events",
    "specs",
    "tasks",
    "ci_watches",
    "routing_records",
    "deployments",
    "audit_log",
)
# Tables whose id counts up by itself: after copying rows with their ids, the counter must
# continue after the largest one.
IDENTITY_TABLES = ("skill_versions", "memory_history", "audit_log")

# (table, column, definition) added after v0.1. Databases created before a column existed get
# it from `add_missing_columns`; the same definitions are in TABLES for new databases.
COLUMN_MIGRATIONS = (
    ("runs", "error_code", "TEXT"),
    ("runs", "paused", "TEXT"),
    ("runs", "input_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("runs", "output_tokens", "INTEGER NOT NULL DEFAULT 0"),
    ("runs", "mode", "TEXT NOT NULL DEFAULT 'single'"),
    ("runs", "agents", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "parent_run_id", "TEXT"),
    ("runs", "context_run_ids", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "workflow_id", "TEXT"),
    ("runs", "workflow_name", "TEXT"),
    ("runs", "skills", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "files", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "permissions", "TEXT NOT NULL DEFAULT '{}'"),
    ("runs", "edges", "TEXT NOT NULL DEFAULT '[]'"),
    ("agents", "description", "TEXT NOT NULL DEFAULT ''"),
    ("agents", "skills", "TEXT NOT NULL DEFAULT '[]'"),
    ("agents", "requirements", "TEXT NOT NULL DEFAULT '{}'"),
    ("skills", "source_ref", "TEXT"),
    ("skills", "author", "TEXT"),
    ("skills", "license", "TEXT"),
    ("providers", "capabilities", "TEXT NOT NULL DEFAULT '{}'"),
    ("providers", "limits", "TEXT NOT NULL DEFAULT '{}'"),
    ("providers", "fallback_provider_id", "TEXT"),
    ("skills", "pinned", "INTEGER NOT NULL DEFAULT 0"),
    ("mcp_servers", "record_outcomes", "INTEGER NOT NULL DEFAULT 0"),
    ("agents", "params", "TEXT NOT NULL DEFAULT '{}'"),
    ("agents", "fallback_provider_ids", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "project_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("runs", "created_by", "TEXT"),
    ("chats", "project_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("chats", "created_by", "TEXT"),
    ("workflows", "project_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("workspaces", "project_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("memory_items", "project_id", "TEXT NOT NULL DEFAULT 'default'"),
    ("approvals", "decided_by", "TEXT"),
    ("providers", "owner_id", "TEXT"),
    ("providers", "shared_projects", "TEXT NOT NULL DEFAULT '[]'"),
    ("runs", "runner_id", "TEXT"),
    ("projects", "share_transcripts", "INTEGER NOT NULL DEFAULT 0"),
    ("projects", "product_owner_agent_id", "TEXT"),
    ("projects", "po_instructions", "TEXT NOT NULL DEFAULT ''"),
    ("projects", "po_model_tier", "TEXT NOT NULL DEFAULT 'default'"),
    ("projects", "po_ask_level", "TEXT NOT NULL DEFAULT 'ask_when_unclear'"),
    ("specs", "prototype_branch", "TEXT"),
    ("specs", "prototype_run_id", "TEXT"),
    ("specs", "feedback", "TEXT NOT NULL DEFAULT '[]'"),
    ("specs", "draft", "TEXT"),
    ("specs", "path", "TEXT"),
    ("specs", "body", "TEXT NOT NULL DEFAULT ''"),
    ("specs", "version", "INTEGER NOT NULL DEFAULT 0"),
    ("specs", "approved_hash", "TEXT"),
    ("specs", "approved_by", "TEXT"),
    ("specs", "approved_at", "TEXT"),
    ("tasks", "claimed_by", "TEXT"),
    ("tasks", "lease_until", "TEXT"),
    ("projects", "tier_providers", "TEXT NOT NULL DEFAULT '{}'"),
    ("agents", "tier", "TEXT NOT NULL DEFAULT 'default'"),
    ("tasks", "tier_reason", "TEXT NOT NULL DEFAULT ''"),
    ("projects", "test_command", "TEXT NOT NULL DEFAULT ''"),
    ("projects", "lint_command", "TEXT NOT NULL DEFAULT ''"),
    ("projects", "pr_granularity", "TEXT NOT NULL DEFAULT 'task'"),
    ("projects", "ci_fix_attempts", "INTEGER NOT NULL DEFAULT 0"),
    ("tasks", "kind", "TEXT NOT NULL DEFAULT ''"),
    ("tasks", "files", "TEXT NOT NULL DEFAULT '[]'"),
    ("tasks", "branch", "TEXT NOT NULL DEFAULT ''"),
    ("tasks", "worktree", "TEXT NOT NULL DEFAULT ''"),
    ("projects", "command_rules", "TEXT NOT NULL DEFAULT '[]'"),
    ("projects", "merge_policy", "TEXT NOT NULL DEFAULT 'manual'"),
    ("projects", "protected_paths", "TEXT NOT NULL DEFAULT '[]'"),
    ("audit_log", "run_id", "TEXT NOT NULL DEFAULT ''"),
    ("audit_log", "agent", "TEXT NOT NULL DEFAULT ''"),
    ("audit_log", "action", "TEXT NOT NULL DEFAULT ''"),
    ("audit_log", "detail", "TEXT NOT NULL DEFAULT ''"),
    ("audit_log", "decision", "TEXT NOT NULL DEFAULT ''"),
    ("audit_log", "approved_by", "TEXT NOT NULL DEFAULT ''"),
    ("audit_log", "outcome", "TEXT NOT NULL DEFAULT ''"),
    ("audit_log", "duration_ms", "INTEGER NOT NULL DEFAULT 0"),
    ("memory_items", "shared", "INTEGER NOT NULL DEFAULT 0"),
    ("memory_items", "author", "TEXT NOT NULL DEFAULT ''"),
)

_TYPES = {
    SQLITE: {"@AUTOID@": "INTEGER PRIMARY KEY AUTOINCREMENT", "@FLOAT@": "REAL"},
    POSTGRESQL: {
        "@AUTOID@": "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY",
        "@FLOAT@": "DOUBLE PRECISION",
    },
}


def statements(dialect: str) -> list[str]:
    """TABLES for one database, split into single statements."""
    script = TABLES
    for token, spelled in _TYPES[dialect].items():
        script = script.replace(token, spelled)
    lines = [line for line in script.splitlines() if not line.lstrip().startswith("--")]
    return [part.strip() for part in "\n".join(lines).split(";") if part.strip()]


def add_missing_columns(tx: Transaction, dialect: str) -> None:
    """Give a database created by an older AgentForge the columns added since (additive only)."""
    for table, column, definition in COLUMN_MIGRATIONS:
        if dialect == POSTGRESQL:
            tx.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {definition}")
            continue
        existing = {row["name"] for row in tx.execute(f"PRAGMA table_info({table})").rows}
        if column not in existing:
            tx.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def baseline(tx: Transaction, dialect: str) -> None:
    """Migration 1: every table as of the first versioned release. Safe to run on any database
    created by AgentForge 0.1 or later, because it only adds what is missing."""
    for statement in statements(dialect):
        tx.execute(statement)
    add_missing_columns(tx, dialect)
