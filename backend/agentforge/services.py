"""Application service container wired at startup and injected into routes."""

from __future__ import annotations

from dataclasses import dataclass

import httpx
from fastapi import Request

from agentforge.config import Settings
from agentforge.provider_service import ProviderService
from agentforge.storage import Storage


@dataclass
class Services:
    settings: Settings
    storage: Storage
    http: httpx.AsyncClient
    providers: ProviderService

    @classmethod
    def create(cls, settings: Settings, http: httpx.AsyncClient | None = None) -> Services:
        storage = Storage(settings.db_path)
        http = http or httpx.AsyncClient()
        return cls(
            settings=settings,
            storage=storage,
            http=http,
            providers=ProviderService(storage, http, settings.provider_timeout_s),
        )

    async def startup(self) -> None:
        await self.storage.fail_interrupted_runs()

    async def shutdown(self) -> None:
        await self.http.aclose()
        self.storage.close()


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services
