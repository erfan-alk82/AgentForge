"""Application service container wired at startup and injected into routes."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from agentforge.config import Settings
from agentforge.storage import Storage


@dataclass
class Services:
    settings: Settings
    storage: Storage

    @classmethod
    def create(cls, settings: Settings) -> Services:
        return cls(settings=settings, storage=Storage(settings.db_path))

    async def startup(self) -> None:
        await self.storage.fail_interrupted_runs()

    async def shutdown(self) -> None:
        self.storage.close()


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services
