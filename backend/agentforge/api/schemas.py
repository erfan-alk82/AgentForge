"""Request and response schemas for the public HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]


class StatusResponse(BaseModel):
    version: str
    provider_count: int
    default_workspace: str
