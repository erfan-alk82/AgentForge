"""Application service container wired at startup and injected into routes."""

from __future__ import annotations

from dataclasses import dataclass

import httpx
from fastapi import Request

from agentforge.agent.run_manager import RunManager
from agentforge.agents_service import AgentService
from agentforge.config import Settings
from agentforge.github_service import GitHubService
from agentforge.monitoring import MonitoringService
from agentforge.provider_service import ProviderService
from agentforge.storage import Storage
from agentforge.workspace_service import WorkspaceService


@dataclass
class Services:
    settings: Settings
    storage: Storage
    http: httpx.AsyncClient
    providers: ProviderService
    runs: RunManager
    workspaces: WorkspaceService
    agents: AgentService
    monitoring: MonitoringService
    github: GitHubService

    @classmethod
    def create(cls, settings: Settings, http: httpx.AsyncClient | None = None) -> Services:
        storage = Storage(settings.db_path)
        http = http or create_http_client()
        github = GitHubService(storage, http, settings.github_api)
        providers = ProviderService(
            storage, http, settings.provider_timeout_s, in_container=settings.in_container
        )
        return cls(
            settings=settings,
            storage=storage,
            http=http,
            providers=providers,
            runs=RunManager(storage, providers, settings, github),
            github=github,
            agents=AgentService(storage, providers),
            monitoring=MonitoringService(
                storage,
                {
                    "Data": settings.data_dir.resolve(),
                    **{
                        "Workspaces"
                        if len(settings.workspace_roots) == 1
                        else f"Workspaces {i}": root
                        for i, root in enumerate(settings.workspace_roots, start=1)
                    },
                },
            ),
            workspaces=WorkspaceService(
                storage, settings.default_workspace, settings.workspace_roots
            ),
        )

    async def startup(self) -> None:
        await self.storage.fail_interrupted_runs()
        await self.workspaces.ensure_default()
        await self.agents.ensure_defaults()

    async def shutdown(self) -> None:
        await self.runs.shutdown()
        await self.http.aclose()
        self.storage.close()


LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "[::1]")


def create_http_client() -> httpx.AsyncClient:
    """HTTP client that honours proxy settings but always reaches local model servers directly."""
    direct = {f"all://{host}": httpx.AsyncHTTPTransport() for host in LOOPBACK_HOSTS}
    return httpx.AsyncClient(mounts=direct)


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services
