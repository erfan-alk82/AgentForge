"""The checks behind `agentforge doctor` (#6).

Nothing here changes the user's data: the database is only opened when its schema is already
current, so a check never migrates it. Messages never contain a key, token or database password.
"""

from __future__ import annotations

import asyncio
import os
import platform
import sqlite3
import sys
import time
from contextlib import closing
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

import httpx

from agentforge import db_upgrade
from agentforge.agent import process_tree
from agentforge.config import Settings
from agentforge.db_config import check_database
from agentforge.github_service import GitHubError, GitHubService
from agentforge.models import ProviderKind, ProviderRecord
from agentforge.provider_health import HealthTracker, probe
from agentforge.provider_service import ProviderService
from agentforge.services import create_http_client
from agentforge.storage import open_storage
from agentforge.storage_contract import StorageBackend

MIN_PYTHON = (3, 11)

State = Literal["ok", "warn", "fail", "info"]
MARKS: dict[State, str] = {"ok": "ok", "warn": "!!", "fail": "FAIL", "info": "--"}


@dataclass(frozen=True)
class Check:
    name: str
    state: State
    summary: str
    details: list[str] = field(default_factory=list)


def python_check(version: tuple[int, ...] = tuple(sys.version_info[:3])) -> Check:
    shown = ".".join(str(part) for part in version)
    if version[:2] >= MIN_PYTHON:
        return Check("Python", "ok", f"{shown} on {platform.system()} {platform.machine()}")
    needed = ".".join(str(part) for part in MIN_PYTHON)
    return Check("Python", "fail", f"{shown}; AgentForge needs {needed} or newer.")


def data_dir_check(settings: Settings) -> Check:
    path = settings.data_dir
    existing = path
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    if not existing.is_dir() or not os.access(existing, os.W_OK):
        return Check("Data folder", "fail", f"{path} can't be written (AGENTFORGE_DATA_DIR).")
    state = "" if path.exists() else " (will be created)"
    return Check("Data folder", "ok", f"{path}{state}")


def workspace_check(settings: Settings) -> Check:
    roots = settings.workspace_roots
    if not roots:
        return Check(
            "Workspace roots",
            "info",
            "not restricted (AGENTFORGE_WORKSPACE_ROOTS is unset).",
            [f"default workspace: {settings.default_workspace}"],
        )
    missing = [str(root) for root in roots if not root.is_dir()]
    if missing:
        return Check("Workspace roots", "fail", f"not a folder: {', '.join(missing)}")
    default = settings.default_workspace.resolve()
    if not any(default.is_relative_to(root.resolve()) for root in roots):
        return Check(
            "Workspace roots",
            "warn",
            f"the default workspace {settings.default_workspace} is outside every root.",
        )
    return Check("Workspace roots", "ok", ", ".join(str(root) for root in roots))


def _schema_is_current(settings: Settings, database_details: list[str]) -> bool:
    if settings.database_url.strip():
        return any("(up to date)" in line for line in database_details)
    if not settings.db_path.is_file():
        return False
    try:
        uri = f"{settings.db_path.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    except sqlite3.Error:
        return False
    return version == db_upgrade.SCHEMA_VERSION


async def _probe_provider(
    client: httpx.AsyncClient,
    service: ProviderService,
    record: ProviderRecord,
    settings: Settings,
    model_call: bool,
) -> Check:
    name = f"Provider {record.name}"
    if model_call:
        result = await service.test(record.id)
        state: State = "ok" if result.ok else "fail"
        return Check(name, state, f"{result.message} ({result.latency_ms} ms)")
    if record.kind not in (ProviderKind.OPENAI_COMPATIBLE, ProviderKind.ANTHROPIC):
        return Check(name, "info", "not checked: this kind needs a model call (--model-call).")
    tracker = HealthTracker()
    started = time.perf_counter()
    await probe(client, record, tracker)
    health = tracker.get(record.id)
    elapsed = round((time.perf_counter() - started) * 1000)
    if health.status == "healthy":
        return Check(name, "ok", f"answered in {elapsed} ms ({record.model})")
    details = []
    if settings.in_container and ("localhost" in record.base_url or "127.0.0.1" in record.base_url):
        details.append("In a container, localhost is the container itself.")
    return Check(name, "fail", health.message or "did not answer.", details)


async def provider_checks(
    storage: StorageBackend, client: httpx.AsyncClient, settings: Settings, model_call: bool
) -> list[Check]:
    records = await storage.list_providers()
    if not records:
        return [Check("Providers", "warn", "none are set up. Add one under AI providers.")]
    service = ProviderService(
        storage, client, settings.provider_timeout_s, in_container=settings.in_container
    )
    return list(
        await asyncio.gather(
            *(_probe_provider(client, service, r, settings, model_call) for r in records)
        )
    )


async def github_check(
    storage: StorageBackend, client: httpx.AsyncClient, settings: Settings
) -> Check:
    github = await GitHubService(storage, client, settings.github_api).client()
    if github is None:
        extra = " Each user connects their own." if settings.auth_mode == "users" else ""
        return Check("GitHub", "info", f"not connected.{extra}")
    try:
        user = await github.request("GET", "/user")
    except GitHubError as exc:
        return Check("GitHub", "fail", str(exc))
    return Check("GitHub", "ok", f"connected as {user['login']}")


def engine_check(settings: Settings) -> Check:
    """Whether the optional Rust extension is installed and which engines would be used."""
    from agentforge.agent.scan import load_scanner
    from agentforge.agent.search import load_engine
    from agentforge.memory.index import PythonMemoryIndex, load_index_engine

    try:
        import agentforge_core  # type: ignore[import-not-found]

        installed = f"installed ({getattr(agentforge_core, '__version__', 'unknown version')})"
    except ImportError:
        installed = "not installed (optional)"
    try:
        memory = load_index_engine(settings.memory_engine)
        engines = [
            f"search: {load_engine(settings.search_engine).name}",
            f"scan: {load_scanner(settings.search_engine).name}",
            f"memory: {'python' if memory is PythonMemoryIndex else 'rust'}",
        ]
    except (ImportError, ValueError) as exc:
        return Check("Rust engine", "fail", f"{installed}. {exc}")
    return Check("Rust engine", "info", installed, engines)


def container_check(settings: Settings) -> Check:
    if settings.in_container:
        return Check("Container", "info", "running in the container image.")
    return Check("Container", "info", "running directly on this machine.")


def sandbox_check() -> Check:
    cleanup = process_tree.method()
    return Check(
        "Command sandbox", "info", f"none. Commands run as your user ({cleanup} cleanup)."
    )


async def _stored_checks(
    settings: Settings,
    database_details: list[str],
    client: httpx.AsyncClient,
    model_call: bool,
) -> list[Check]:
    if not _schema_is_current(settings, database_details):
        note = "not checked: start AgentForge once to create or upgrade the database."
        return [Check("Providers", "info", note), Check("GitHub", "info", note)]
    storage = None
    try:
        storage = open_storage(settings)
        checks = await provider_checks(storage, client, settings, model_call)
        checks.append(await github_check(storage, client, settings))
        return checks
    except Exception as exc:  # doctor reports a broken setup instead of crashing on it
        return [Check("Providers and GitHub", "fail", f"{type(exc).__name__}: {exc}")]
    finally:
        if storage is not None:
            storage.close()


async def run_checks(
    settings: Settings,
    *,
    model_call: bool = False,
    client: httpx.AsyncClient | None = None,
) -> list[Check]:
    database = check_database(settings)
    checks = [
        python_check(),
        data_dir_check(settings),
        Check("Database", "ok" if database.ok else "fail", database.summary, database.details),
        workspace_check(settings),
    ]
    if database.ok:
        own_client = client is None
        http = client or create_http_client()
        try:
            checks += await _stored_checks(settings, database.details, http, model_call)
        finally:
            if own_client:
                await http.aclose()
    checks += [engine_check(settings), container_check(settings), sandbox_check()]
    return checks


def passed(checks: list[Check]) -> bool:
    return all(check.state != "fail" for check in checks)


def render_text(checks: list[Check]) -> str:
    lines: list[str] = []
    for check in checks:
        lines.append(f"[{MARKS[check.state]}] {check.name}: {check.summary}")
        lines += [f"       {detail}" for detail in check.details]
    return "\n".join(lines)


def as_json(checks: list[Check]) -> dict[str, Any]:
    return {"ok": passed(checks), "checks": [asdict(check) for check in checks]}


__all__ = ["Check", "as_json", "passed", "render_text", "run_checks"]
