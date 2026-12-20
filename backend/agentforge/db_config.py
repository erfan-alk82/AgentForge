"""The database connection setting: validate it, and check that the database is usable (#65).

`AGENTFORGE_DATABASE_URL` selects PostgreSQL. When it is unset the embedded SQLite file in the
data folder is used. The URL holds the password, so it never appears in a message, a log line or
an API response: use `redact_url` for display and `describe_target` for a summary.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from agentforge.config import Settings
from agentforge.database import (
    DatabaseUnavailableError,
    describe_connection_error,
    require_psycopg,
    scrub_password,
)
from agentforge.migrations import LATEST_VERSION

logger = logging.getLogger(__name__)

SETTING = "AGENTFORGE_DATABASE_URL"
EXAMPLE = "postgresql://USER:PASSWORD@HOST:5432/DATABASE"
SCHEMES = ("postgresql", "postgres")
SSL_MODES = ("disable", "allow", "prefer", "require", "verify-ca", "verify-full")
UNENCRYPTED_MODES = ("disable", "allow", "prefer")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
CHECK_TIMEOUT_S = 10
TLS_SQL = "SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()"


class DatabaseConfigError(ValueError):
    """The database setting is wrong. The message says how to fix it and never shows the URL."""


@dataclass(frozen=True)
class DatabaseTarget:
    host: str
    port: int
    database: str
    user: str
    # The mode in effect, after the default for remote servers.
    sslmode: str
    local: bool
    # Ready to connect with. Contains the password: never log or display it.
    url: str = field(repr=False)

    @property
    def encrypted_by_policy(self) -> bool:
        return self.sslmode not in UNENCRYPTED_MODES


def parse_database_url(raw: str) -> DatabaseTarget:
    """Validate the URL. Remote servers get `sslmode=require` unless the URL says otherwise."""
    text = raw.strip()
    parts = urlsplit(text)
    if parts.scheme not in SCHEMES:
        shown = f' (it starts with "{parts.scheme}://")' if parts.scheme else ""
        raise DatabaseConfigError(
            f"{SETTING} must be a PostgreSQL URL{shown}, for example {EXAMPLE}. "
            "Leave it unset to use the embedded SQLite file."
        )
    query = dict(parse_qsl(parts.query))
    host = parts.hostname or query.get("host", "")
    if not host:
        raise DatabaseConfigError(f"{SETTING} has no host. Use a URL like {EXAMPLE}.")
    try:
        port = parts.port or 5432
    except ValueError:
        raise DatabaseConfigError(f"The port in {SETTING} is not a number (1-65535).") from None
    database = unquote(parts.path.lstrip("/"))
    if not database:
        raise DatabaseConfigError(f"{SETTING} has no database name. Use a URL like {EXAMPLE}.")
    sslmode = query.get("sslmode")
    if sslmode is not None and sslmode not in SSL_MODES:
        raise DatabaseConfigError(f"sslmode in {SETTING} must be one of: {', '.join(SSL_MODES)}.")
    local = host in LOCAL_HOSTS or host.startswith("/")
    url = text
    if sslmode is None and not local:
        sslmode = "require"
        url += ("&" if parts.query else "?") + "sslmode=require"
    elif sslmode is None:
        sslmode = "prefer"
    if not local and sslmode in UNENCRYPTED_MODES:
        logger.warning(
            "The connection to the database at %s is not required to use TLS (sslmode=%s).",
            host,
            sslmode,
        )
    return DatabaseTarget(
        host=host,
        port=port,
        database=database,
        user=unquote(parts.username or ""),
        sslmode=sslmode,
        local=local,
        url=url,
    )


def database_target(settings: Settings) -> DatabaseTarget | None:
    """The PostgreSQL server to use, or None for the embedded SQLite file."""
    if not settings.database_url.strip():
        return None
    return parse_database_url(settings.database_url)


def redact_url(url: str) -> str:
    """The URL with its password replaced, safe to show."""
    parts = urlsplit(url)
    netloc = parts.netloc
    if "@" in netloc:
        userinfo, host = netloc.rsplit("@", 1)
        user = userinfo.split(":", 1)[0]
        netloc = f"{user}:***@{host}" if ":" in userinfo else f"{user}@{host}"
    query = "&".join(
        f"{name}=***" if name.lower() == "password" else f"{name}={value}"
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
    )
    return parts._replace(netloc=netloc, query=query).geturl()


def describe_target(target: DatabaseTarget) -> str:
    who = f"{target.user}@" if target.user else ""
    return f"{who}{target.host}:{target.port}/{target.database}"


@dataclass
class DatabaseCheck:
    ok: bool
    summary: str
    details: list[str] = field(default_factory=list)


def check_database(settings: Settings) -> DatabaseCheck:
    """Look at the configured database without changing it. Used by `agentforge doctor`."""
    try:
        target = database_target(settings)
    except DatabaseConfigError as error:
        return DatabaseCheck(False, str(error))
    if target is None:
        return _check_sqlite(settings.db_path)
    return _check_postgres(target)


def _check_sqlite(path: Path) -> DatabaseCheck:
    folder = path.parent
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    writable = os.access(folder, os.W_OK) and (not path.exists() or os.access(path, os.W_OK))
    if not writable:
        return DatabaseCheck(
            False,
            f"SQLite file {path} can't be written. Make the data folder writable "
            "(AGENTFORGE_DATA_DIR) or choose another.",
        )
    state = f"{path.stat().st_size // 1024} KiB" if path.exists() else "will be created"
    return DatabaseCheck(True, f"SQLite file {path} ({state})")


def _check_postgres(target: DatabaseTarget) -> DatabaseCheck:
    summary = f"PostgreSQL at {describe_target(target)}"
    try:
        psycopg = require_psycopg()
    except DatabaseUnavailableError as error:
        return DatabaseCheck(False, f"{summary}. {error}")
    try:
        with psycopg.connect(target.url, connect_timeout=CHECK_TIMEOUT_S, autocommit=True) as conn:
            version = str(conn.execute("SELECT version()").fetchone()[0]).split(",")[0]
            encrypted = bool(conn.execute(TLS_SQL).fetchone()[0])
            known = conn.execute("SELECT to_regclass('schema_migrations')").fetchone()[0]
            newest = (
                conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
                if known
                else None
            )
    except Exception as error:
        return DatabaseCheck(False, f"{summary}. {describe_connection_error(error, target.url)}")
    details = [version, f"connection {'encrypted with TLS' if encrypted else 'not encrypted'}"]
    if not encrypted and not target.local:
        details.append("WARNING: this server is not on this machine and the connection is plain")
    if newest is None:
        details.append("no schema yet: it is created at the first start")
    elif newest > LATEST_VERSION:
        return DatabaseCheck(
            False,
            f"{summary}. Its schema (version {newest}) is newer than this AgentForge knows "
            f"(version {LATEST_VERSION}). Upgrade AgentForge.",
            details,
        )
    else:
        pending = "up to date" if newest == LATEST_VERSION else f"version {LATEST_VERSION} pending"
        details.append(f"schema version {newest} ({pending})")
    return DatabaseCheck(True, summary, [scrub_password(d, target.url) for d in details])
