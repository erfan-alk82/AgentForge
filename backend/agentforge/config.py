"""Centralized, environment-driven configuration."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


def _csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    data_dir: Path = Path("data")
    default_workspace: Path = Path("data/workspace")
    allowed_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1")
    max_agent_steps: int = 25
    # Workflow branches that may run at the same time in one task (1 = one after another).
    max_parallel_agents: int = 3
    provider_timeout_s: float = 120.0
    # Seconds between token-free provider health probes; 0 turns them off.
    health_interval_s: float = 0.0
    command_timeout_s: float = 120.0
    max_tool_output_chars: int = 16_000
    # "auto" uses the optional Rust extension when installed, else pure Python.
    search_engine: str = "auto"
    # Memory index engine: "auto" (Rust when installed), "python" or "rust" (memory/index.py).
    memory_engine: str = "auto"
    # After a completed task, one model call suggests memories for the user to confirm.
    memory_extract: bool = True
    # Add the projectmem MCP server on first start and create `.projectmem/` in task folders.
    projectmem_auto: bool = False
    # Set by the Docker image; changes hints such as how to reach host model servers.
    in_container: bool = False
    # When non-empty, every workspace must live under one of these folders.
    workspace_roots: tuple[Path, ...] = ()
    github_api: str = "https://api.github.com"
    # GitHub Enterprise Server's address, used for the API, git and links (#203). Empty: github.com.
    github_url: str = ""
    # A PEM file for a private certificate authority. Certificates are always checked.
    github_ca_file: str = ""
    # Skill catalogue (ECC, https://ecc.tools): a GitHub repo with skills/<name>/SKILL.md.
    skills_repo: str = "affaan-m/ECC"
    skills_ref: str = "main"
    skills_raw_base: str = "https://raw.githubusercontent.com"
    # Optional community index of agent packages (an https:// URL of a JSON file).
    packages_index_url: str = ""
    # A PostgreSQL URL for a shared database; empty uses the embedded SQLite file. It holds the
    # password, so it stays out of repr() and never goes to the browser (db_config.py).
    database_url: str = field(default="", repr=False)
    # API authentication (auth.py): "local", "users" or "off".
    auth_mode: str = "local"
    # A fixed local token instead of a new one each launch. Keep it secret.
    auth_token: str = field(default="", repr=False)
    # A folder shared with the UI's web server (Docker), where the local token is written.
    auth_shared_dir: str = ""
    # How long a sign-in lasts.
    session_hours: int = 168
    # External coding-agent CLIs tasks may use (ADR 0048); empty: only the native loop.
    external_workers: tuple[str, ...] = ()
    worker_timeout_s: float = 1800.0
    # The key that encrypts saved secrets; empty uses the OS store or a key file (ADR 0018).
    secret_key: str = field(default="", repr=False)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "agentforge.db"

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        data_dir = Path(env.get("AGENTFORGE_DATA_DIR", "data"))
        defaults = cls()
        return cls(
            host=env.get("AGENTFORGE_HOST", defaults.host),
            port=int(env.get("AGENTFORGE_PORT", defaults.port)),
            data_dir=data_dir,
            default_workspace=Path(
                env.get("AGENTFORGE_DEFAULT_WORKSPACE", str(data_dir / "workspace"))
            ),
            allowed_origins=_csv(env["AGENTFORGE_ALLOWED_ORIGINS"])
            if "AGENTFORGE_ALLOWED_ORIGINS" in env
            else defaults.allowed_origins,
            allowed_hosts=_csv(env["AGENTFORGE_ALLOWED_HOSTS"])
            if "AGENTFORGE_ALLOWED_HOSTS" in env
            else defaults.allowed_hosts,
            max_agent_steps=int(env.get("AGENTFORGE_MAX_AGENT_STEPS", defaults.max_agent_steps)),
            max_parallel_agents=max(
                1, int(env.get("AGENTFORGE_MAX_PARALLEL_AGENTS", defaults.max_parallel_agents))
            ),
            provider_timeout_s=float(
                env.get("AGENTFORGE_PROVIDER_TIMEOUT_S", defaults.provider_timeout_s)
            ),
            health_interval_s=float(env.get("AGENTFORGE_HEALTH_INTERVAL_S", "300")),
            command_timeout_s=float(
                env.get("AGENTFORGE_COMMAND_TIMEOUT_S", defaults.command_timeout_s)
            ),
            search_engine=env.get("AGENTFORGE_SEARCH_ENGINE", defaults.search_engine),
            memory_engine=env.get("AGENTFORGE_MEMORY_ENGINE", defaults.memory_engine),
            memory_extract=env.get("AGENTFORGE_MEMORY_EXTRACT", "1").strip().lower()
            not in ("0", "false", "no", "off"),
            projectmem_auto=env.get("AGENTFORGE_PROJECTMEM", "1").strip().lower()
            not in ("0", "false", "no", "off"),
            in_container=env.get("AGENTFORGE_IN_CONTAINER", "") == "1",
            github_api=env.get("AGENTFORGE_GITHUB_API") or _api_of(env) or defaults.github_api,
            github_url=_github_url(env),
            github_ca_file=env.get("AGENTFORGE_GITHUB_CA_FILE", "").strip(),
            skills_repo=env.get("AGENTFORGE_SKILLS_REPO", defaults.skills_repo),
            skills_ref=env.get("AGENTFORGE_SKILLS_REF", defaults.skills_ref),
            skills_raw_base=env.get("AGENTFORGE_SKILLS_RAW_BASE", defaults.skills_raw_base),
            packages_index_url=env.get("AGENTFORGE_PACKAGES_INDEX_URL", ""),
            database_url=env.get("AGENTFORGE_DATABASE_URL", "").strip(),
            auth_mode=env.get("AGENTFORGE_AUTH", defaults.auth_mode).strip().lower(),
            auth_token=env.get("AGENTFORGE_AUTH_TOKEN", "").strip(),
            secret_key=env.get("AGENTFORGE_SECRET_KEY", "").strip(),
            external_workers=_csv(env.get("AGENTFORGE_EXTERNAL_WORKERS", "")),
            worker_timeout_s=float(
                env.get("AGENTFORGE_WORKER_TIMEOUT_S", defaults.worker_timeout_s)
            ),
            auth_shared_dir=env.get("AGENTFORGE_AUTH_SHARED_DIR", "").strip(),
            session_hours=max(1, int(env.get("AGENTFORGE_SESSION_HOURS", defaults.session_hours))),
            workspace_roots=tuple(Path(p) for p in _csv(env.get("AGENTFORGE_WORKSPACE_ROOTS", ""))),
        )


def _github_url(env: Mapping[str, str]) -> str:
    url = env.get("AGENTFORGE_GITHUB_URL", "").strip().rstrip("/")
    if url and not url.startswith("https://"):
        # A token is sent there, so never in clear text.
        raise ValueError("AGENTFORGE_GITHUB_URL must start with https://.")
    return url


def _api_of(env: Mapping[str, str]) -> str:
    url = _github_url(env)
    return f"{url}/api/v3" if url else ""
