"""Agent profiles and team composition.

An agent profile is configuration, not code: a role, an optional model
provider, extra instructions, an allowed tool set and a step limit. The team
setting maps each team role to a profile. Safety rules are not configurable:
planners and reviewers are always read-only, and every write or command
still needs the user's approval (see agent/team.py and agent/loop.py).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from agentforge.agent.tools import TOOLS, TOOLS_BY_NAME
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.models import AgentRecord, AgentRole, ProviderRecord, RunAgent, RunMode, utcnow
from agentforge.provider_service import ProviderService
from agentforge.storage import Storage

TEAM_SETTING = "team"
ALL_TOOLS = [tool.name for tool in TOOLS]
READ_ONLY_TOOLS = [tool.name for tool in TOOLS if not tool.requires_approval]

DEFAULT_AGENTS = (
    ("Planner", AgentRole.PLANNER, READ_ONLY_TOOLS, "Prefer few, concrete, verifiable steps."),
    ("Coder", AgentRole.EXECUTOR, ALL_TOOLS, "Write clean, tested code. Keep changes minimal."),
    ("Reviewer", AgentRole.REVIEWER, READ_ONLY_TOOLS, "Check correctness, tests and docs."),
)


@dataclass(frozen=True)
class AgentInput:
    name: str
    role: AgentRole
    provider_id: str | None
    instructions: str
    tools: list[str]
    max_steps: int


@dataclass(frozen=True)
class Assignment:
    """Who fills a role in one run, and with which provider."""

    role: str
    agent: AgentRecord | None
    provider: ProviderRecord

    def snapshot(self) -> RunAgent:
        return RunAgent(
            role=self.role,
            agent_id=self.agent.id if self.agent else None,
            name=self.agent.name if self.agent else "Agent",
            provider_id=self.provider.id,
            provider_name=self.provider.name,
            model=self.provider.model,
        )


class AgentService:
    def __init__(self, storage: Storage, providers: ProviderService) -> None:
        self._storage = storage
        self._providers = providers

    async def ensure_defaults(self) -> None:
        if await self._storage.list_agents():
            return
        for name, role, tools, instructions in DEFAULT_AGENTS:
            await self._save(None, AgentInput(name, role, None, instructions, tools, 25))
        await self.set_team({})

    async def list(self) -> list[AgentRecord]:
        return await self._storage.list_agents()

    async def get(self, agent_id: str) -> AgentRecord:
        agent = await self._storage.get_agent(agent_id)
        if agent is None:
            raise NotFoundError("agent_not_found", "Agent not found.")
        return agent

    async def create(self, data: AgentInput) -> AgentRecord:
        return await self._save(None, data)

    async def update(self, agent_id: str, data: AgentInput) -> AgentRecord:
        current = await self.get(agent_id)
        team = await self.get_team()
        if team.get(current.role.value) == agent_id and data.role != current.role:
            raise ConflictError(
                "agent_in_team", "This agent fills a team role. Assign another agent first."
            )
        return await self._save(current, data)

    async def delete(self, agent_id: str) -> None:
        agent = await self.get(agent_id)
        if (await self.get_team()).get(agent.role.value) == agent_id:
            raise ConflictError(
                "agent_in_team", "This agent fills a team role. Assign another agent first."
            )
        await self._storage.delete_agent(agent_id)

    async def get_team(self) -> dict[str, str]:
        """Role -> agent id; missing roles fall back to the first agent with that role."""
        stored = await self._storage.get_setting(TEAM_SETTING) or {}
        agents = await self.list()
        team: dict[str, str] = {}
        for role in AgentRole:
            valid = {a.id for a in agents if a.role == role}
            chosen = stored.get(role.value)
            fallback = next((a.id for a in agents if a.role == role), None)
            if chosen in valid:
                team[role.value] = chosen
            elif fallback:
                team[role.value] = fallback
        return team

    async def set_team(self, mapping: dict[str, str]) -> dict[str, str]:
        for role, agent_id in mapping.items():
            agent = await self.get(agent_id)
            if agent.role.value != role:
                raise AppError("agent_wrong_role", f"{agent.name} is not a {role}.")
        merged = {**(await self.get_team()), **mapping}
        await self._storage.set_setting(TEAM_SETTING, merged)
        return merged

    async def resolve(
        self,
        mode: RunMode,
        default_provider_id: str,
        agent_id: str | None,
        team_override: dict[str, str] | None,
    ) -> list[Assignment]:
        """Decide which agent and provider fills each role of a run."""
        if mode is RunMode.SINGLE:
            agent = await self.get(agent_id) if agent_id else None
            return [await self._assign("agent", agent, default_provider_id)]
        team = {**(await self.get_team()), **(team_override or {})}
        assignments = []
        for role in AgentRole:
            if role.value not in team:
                raise AppError("team_incomplete", f"No agent is assigned to the {role} role.")
            agent = await self.get(team[role.value])
            if agent.role != role:
                raise AppError("agent_wrong_role", f"{agent.name} is not a {role}.")
            assignments.append(await self._assign(role.value, agent, default_provider_id))
        return assignments

    # -- internals ------------------------------------------------------------

    async def _assign(
        self, role: str, agent: AgentRecord | None, default_provider_id: str
    ) -> Assignment:
        provider_id = (agent.provider_id if agent else None) or default_provider_id
        return Assignment(role, agent, await self._providers.get(provider_id))

    async def _save(self, current: AgentRecord | None, data: AgentInput) -> AgentRecord:
        unknown = sorted(set(data.tools) - TOOLS_BY_NAME.keys())
        if unknown:
            raise AppError("unknown_tools", f"Unknown tools: {', '.join(unknown)}.")
        if data.provider_id:
            await self._providers.get(data.provider_id)
        record = AgentRecord(
            id=current.id if current else uuid.uuid4().hex,
            name=data.name,
            role=data.role,
            provider_id=data.provider_id,
            instructions=data.instructions,
            # Keep the catalogue order so the UI and prompts are stable.
            tools=[name for name in ALL_TOOLS if name in data.tools],
            max_steps=data.max_steps,
            created_at=current.created_at if current else utcnow(),
        )
        return await self._storage.save_agent(record)
