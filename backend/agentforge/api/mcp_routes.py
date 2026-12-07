"""HTTP routes for MCP servers: configure, discover tools, set tool modes.

Environment values are write-only: responses list the variable names only.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from agentforge.mcp_service import McpServerInput
from agentforge.models import McpServerRecord, McpToolMode
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
MAX_ARGS = 50
MAX_ENV = 50


class McpServerIn(BaseModel):
    name: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    command: str = Field(min_length=1, max_length=500)
    args: list[Annotated[str, Field(max_length=2000)]] = Field(default=[], max_length=MAX_ARGS)
    # Name -> value. null keeps the stored value; omit a name to remove it.
    env: dict[str, Annotated[str, Field(max_length=4000)] | None] = Field(
        default={}, max_length=MAX_ENV
    )
    enabled: bool = True

    def to_input(self) -> McpServerInput:
        return McpServerInput(
            name=self.name,
            command=self.command.strip(),
            args=self.args,
            env=self.env,
            enabled=self.enabled,
        )


class McpToolOut(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]
    mode: McpToolMode


class McpServerOut(BaseModel):
    id: str
    name: str
    command: str
    args: list[str]
    env_names: list[str]
    enabled: bool
    tools: list[McpToolOut]
    last_error: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, server: McpServerRecord) -> McpServerOut:
        return cls(
            id=server.id,
            name=server.name,
            command=server.command,
            args=server.args,
            env_names=sorted(server.env),
            enabled=server.enabled,
            tools=[McpToolOut(**t.model_dump()) for t in server.tools],
            last_error=server.last_error,
            created_at=server.created_at,
            updated_at=server.updated_at,
        )


class McpModesIn(BaseModel):
    modes: dict[str, McpToolMode] = Field(max_length=500)


@router.get("/api/v1/mcp/servers", response_model=list[McpServerOut])
async def list_servers(services: ServicesDep) -> list[McpServerOut]:
    return [McpServerOut.of(s) for s in await services.mcp.list()]


@router.post("/api/v1/mcp/servers", response_model=McpServerOut, status_code=201)
async def create_server(body: McpServerIn, services: ServicesDep) -> McpServerOut:
    return McpServerOut.of(await services.mcp.create(body.to_input()))


@router.put("/api/v1/mcp/servers/{server_id}", response_model=McpServerOut)
async def update_server(server_id: str, body: McpServerIn, services: ServicesDep) -> McpServerOut:
    return McpServerOut.of(await services.mcp.update(server_id, body.to_input()))


@router.delete("/api/v1/mcp/servers/{server_id}", status_code=204)
async def delete_server(server_id: str, services: ServicesDep) -> Response:
    await services.mcp.delete(server_id)
    return Response(status_code=204)


@router.post("/api/v1/mcp/servers/{server_id}/discover", response_model=McpServerOut)
async def discover_tools(server_id: str, services: ServicesDep) -> McpServerOut:
    return McpServerOut.of(await services.mcp.discover(server_id))


@router.put("/api/v1/mcp/servers/{server_id}/tools", response_model=McpServerOut)
async def set_tool_modes(server_id: str, body: McpModesIn, services: ServicesDep) -> McpServerOut:
    return McpServerOut.of(await services.mcp.set_modes(server_id, body.modes))
