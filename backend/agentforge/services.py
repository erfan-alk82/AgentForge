"""Application service container wired at startup and injected into routes."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from fastapi import Request

from agentforge import projectmem
from agentforge.agent.run_manager import RunManager
from agentforge.agent.scan import load_scanner
from agentforge.agents_service import AgentService
from agentforge.auth import AuthService
from agentforge.backups import BackupService
from agentforge.chat_service import ChatService
from agentforge.config import Settings
from agentforge.data_transfer import DataTransferService
from agentforge.deployments import Deployments
from agentforge.erase import EraseService
from agentforge.github_service import GitHubService
from agentforge.issues import IssueService
from agentforge.mcp_service import McpService
from agentforge.memory import MemoryService
from agentforge.monitoring import MonitoringService
from agentforge.packages_service import PackageService
from agentforge.projects import ProjectService
from agentforge.provider_health import HealthMonitor
from agentforge.provider_service import ProviderService
from agentforge.repos import RepoService
from agentforge.retention import RetentionService
from agentforge.runners import RunnerHub
from agentforge.skills_service import SkillService
from agentforge.specs import SpecService
from agentforge.storage import open_storage
from agentforge.storage_contract import INTERRUPTED, StorageBackend
from agentforge.tracker import TaskTracker
from agentforge.workflow_service import WorkflowService
from agentforge.workspace_insights import WorkspaceInsights
from agentforge.workspace_service import WorkspaceService

logger = logging.getLogger(__name__)


@dataclass
class Services:
    settings: Settings
    storage: StorageBackend
    http: httpx.AsyncClient
    providers: ProviderService
    runs: RunManager
    workspaces: WorkspaceService
    agents: AgentService
    monitoring: MonitoringService
    github: GitHubService
    repos: RepoService
    issues: IssueService
    deployments: Deployments
    workflows: WorkflowService
    skills: SkillService
    insights: WorkspaceInsights
    chats: ChatService
    mcp: McpService
    memory: MemoryService
    health: HealthMonitor
    packages: PackageService
    auth: AuthService
    projects: ProjectService
    runner_hub: RunnerHub
    specs: SpecService
    tracker: TaskTracker
    data: DataTransferService
    retention: RetentionService
    backups: BackupService
    erase: EraseService

    @classmethod
    def create(cls, settings: Settings, http: httpx.AsyncClient | None = None) -> Services:
        storage = open_storage(settings)
        http = http or create_http_client()
        github = GitHubService(
            storage, http, settings.github_api, settings.github_url, settings.github_ca_file
        )
        providers = ProviderService(
            storage, http, settings.provider_timeout_s, in_container=settings.in_container
        )
        agents = AgentService(storage, providers)
        workspaces = WorkspaceService(storage, settings.default_workspace, settings.workspace_roots)
        mcp = McpService(storage)
        memory = MemoryService(storage, settings.memory_engine)
        workflows = WorkflowService(storage, agents)
        runner_hub = RunnerHub()
        projects = ProjectService(storage)
        return cls(
            settings=settings,
            storage=storage,
            http=http,
            providers=providers,
            runs=RunManager(storage, providers, settings, github, mcp, memory, runner_hub, agents),
            memory=memory,
            health=HealthMonitor(storage, http, providers.health, settings.health_interval_s),
            mcp=mcp,
            github=github,
            repos=RepoService(storage, github),
            issues=IssueService(storage, github),
            deployments=Deployments(storage, http, settings),
            agents=agents,
            workflows=workflows,
            packages=PackageService(
                storage,
                http,
                providers,
                agents,
                workflows,
                raw_base=settings.skills_raw_base,
                index_url=settings.packages_index_url,
                github_connected=github.connected,
            ),
            skills=SkillService(
                storage,
                http,
                github,
                api_base=settings.github_api,
                repo=settings.skills_repo,
                ref=settings.skills_ref,
                raw_base=settings.skills_raw_base,
                # Folder sources follow the same allowed roots as workspaces.
                resolve_folder=workspaces.resolve_path,
            ),
            insights=WorkspaceInsights(load_scanner(settings.search_engine)),
            chats=ChatService(storage, providers),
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
            workspaces=workspaces,
            auth=AuthService(storage, settings),
            projects=projects,
            runner_hub=runner_hub,
            specs=SpecService(storage, providers, agents, settings.data_dir),
            tracker=TaskTracker(storage),
            data=DataTransferService(storage, agents, workflows, projects),
            retention=RetentionService(storage),
            backups=BackupService(storage, settings),
            erase=EraseService(
                storage,
                memory,
                workspaces,
                agents,
                workflows,
                mcp,
                projectmem_auto=settings.projectmem_auto,
            ),
        )

    async def startup(self) -> None:
        encrypted = await self.storage.encrypt_secrets()
        if encrypted:
            logger.warning("Encrypted %d saved secrets. Older backups still hold them.", encrypted)
        await self.auth.startup()
        await self.projects.startup()
        for run_id in await self.storage.fail_interrupted_runs():
            # A terminal event ends open event streams; team runs can still resume (ADR 0013).
            await self.storage.add_event(run_id, "run.failed", {"error": INTERRUPTED})
        await self.workspaces.ensure_default()
        await self.agents.ensure_defaults()
        await self.workflows.ensure_default()
        if self.settings.projectmem_auto:
            await projectmem.ensure_default(self.mcp, self.storage)
        await self.deployments.startup()
        self.health.start()
        self.retention.start()
        self.backups.start()

    async def shutdown(self) -> None:
        await self.health.stop()
        await self.deployments.shutdown()
        await self.retention.stop()
        await self.backups.stop()
        await self.runs.shutdown()
        await self.github.aclose()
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
