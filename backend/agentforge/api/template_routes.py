"""HTTP routes for ready-made agent templates (see agent_templates.py)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from agentforge.agent.tools import TOOLS
from agentforge.agent_templates import TEMPLATES, AgentTemplate, add_template
from agentforge.api.schemas import AgentOut
from agentforge.models import AgentRole
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


class TemplateOut(BaseModel):
    key: str
    name: str
    role: AgentRole
    description: str
    instructions: str
    tools: list[str]
    max_steps: int
    suggested_skills: list[str]
    read_only: bool

    @classmethod
    def of(cls, template: AgentTemplate, writing_tools: set[str]) -> TemplateOut:
        return cls(
            key=template.key,
            name=template.name,
            role=template.role,
            description=template.description,
            instructions=template.instructions,
            tools=list(template.tools),
            max_steps=template.max_steps,
            suggested_skills=list(template.suggested_skills),
            read_only=not writing_tools.intersection(template.tools),
        )


class AddedTemplateOut(BaseModel):
    agent: AgentOut
    attached_skills: list[str]
    missing_skills: list[str]


@router.get("/api/v1/agents/templates", response_model=list[TemplateOut])
async def list_templates() -> list[TemplateOut]:
    writing = {tool.name for tool in TOOLS if tool.requires_approval}
    return [TemplateOut.of(template, writing) for template in TEMPLATES]


@router.post("/api/v1/agents/templates/{key}", response_model=AddedTemplateOut, status_code=201)
async def add_agent_template(key: str, services: ServicesDep) -> AddedTemplateOut:
    added = await add_template(services.agents, services.storage, key)
    return AddedTemplateOut(
        agent=AgentOut.from_record(added.agent),
        attached_skills=added.attached_skills,
        missing_skills=added.missing_skills,
    )
