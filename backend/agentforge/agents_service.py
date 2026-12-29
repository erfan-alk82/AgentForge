"""Agent profiles and team composition.

An agent profile is configuration, not code: a role, an optional model
provider, extra instructions, an allowed tool set and a step limit. The team
setting maps each team role to a profile. Safety rules are not configurable:
planners and reviewers are always read-only, and every write or command
still needs the user's approval (see agent/team.py and agent/loop.py).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace

from agentforge import tiers
from agentforge.agent.tools import TOOLS, TOOLS_BY_NAME
from agentforge.budgets import today, used_up
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.identity import project_for_new_rows
from agentforge.model_selection import select
from agentforge.models import (
    AgentRecord,
    AgentRole,
    ModelParams,
    ModelRequirements,
    ModelTier,
    ProviderRecord,
    ProviderUsage,
    RunAgent,
    RunMode,
    utcnow,
)
from agentforge.provider_service import ProviderService
from agentforge.storage_contract import StorageBackend

TEAM_SETTING = "team"
CLASSIC_EDGES = (("planner", "executor"), ("executor", "reviewer"))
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
    description: str = ""
    skills: list[str] = field(default_factory=list)
    requirements: ModelRequirements = field(default_factory=ModelRequirements)
    params: ModelParams = field(default_factory=ModelParams)
    fallback_provider_ids: list[str] = field(default_factory=list)
    tier: ModelTier = "default"


@dataclass(frozen=True)
class Assignment:
    """Who fills a role (or workflow node) in one run, and with which provider."""

    role: str
    agent: AgentRecord | None
    provider: ProviderRecord
    node_id: str | None = None
    job: str = ""
    # Why the provider was picked, when it came from the agent's requirements.
    selection: str | None = None
    # The tier whose model this is; "default" means the agent's own model.
    tier: ModelTier = "default"

    @property
    def key(self) -> str:
        return self.node_id or self.role

    def snapshot(self) -> RunAgent:
        return RunAgent(
            role=self.role,
            agent_id=self.agent.id if self.agent else None,
            name=self.agent.name if self.agent else "Agent",
            provider_id=self.provider.id,
            provider_name=self.provider.name,
            model=self.provider.model,
            node_id=self.node_id,
            job=self.job,
            selection=self.selection,
            tier=self.tier,
        )


@dataclass(frozen=True)
class Lineup:
    """Everything a run needs to know about who works and in which order."""

    assignments: list[Assignment]
    edges: list[tuple[str, str]] = field(default_factory=list)
    delegation: bool = False
    workflow_id: str | None = None
    workflow_name: str | None = None


class AgentService:
    def __init__(self, storage: StorageBackend, providers: ProviderService) -> None:
        self._storage = storage
        self._providers = providers

    async def ensure_defaults(self) -> None:
        if await self._storage.list_agents():
            return
        for name, role, tools, instructions in DEFAULT_AGENTS:
            await self._save(None, AgentInput(name, role, None, instructions, tools, 25, ""))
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
        flows = [w.name for w in await self._storage.list_workflows() if agent_id in w.agent_ids]
        if flows:
            raise ConflictError(
                "agent_in_workflow",
                f"{agent.name} is used in {', '.join(flows)}. "
                "Remove it from those workflows first.",
            )
        leads = [
            p.name
            for p in await self._storage.list_projects()
            if p.product_owner_agent_id == agent_id
        ]
        if leads:
            raise ConflictError(
                "agent_is_product_owner",
                f"{agent.name} is the product owner of {', '.join(leads)}. "
                "Choose another one first.",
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
    ) -> Lineup:
        """Decide which agent and provider fills each role of a single or classic team run."""
        if mode is RunMode.SINGLE:
            agent = await self.get(agent_id) if agent_id else None
            return Lineup([await self.assign("agent", agent, default_provider_id)])
        team = {**(await self.get_team()), **(team_override or {})}
        assignments = []
        for role in AgentRole:
            if role.value not in team:
                raise AppError("team_incomplete", f"No agent is assigned to the {role} role.")
            agent = await self.get(team[role.value])
            if agent.role != role:
                raise AppError("agent_wrong_role", f"{agent.name} is not a {role}.")
            assignments.append(await self.assign(role.value, agent, default_provider_id))
        return Lineup(assignments, edges=list(CLASSIC_EDGES))

    async def assign(
        self,
        role: str,
        agent: AgentRecord | None,
        default_provider_id: str,
        *,
        node_id: str | None = None,
        job: str = "",
        tier: ModelTier | None = None,
    ) -> Assignment:
        """Give a job to an agent. A tier (the task's, else the agent's) decides the model."""
        tier = tier or (agent.tier if agent else "default")
        if tier != "default":
            name = agent.name if agent else role
            provider, reason, used = await self._for_tier(
                tier,
                name,
                default_provider_id,
                local_only=bool(agent and agent.requirements.local_only),
            )
            return Assignment(
                role, agent, provider, node_id=node_id, job=job, selection=reason, tier=used
            )
        if agent and not agent.provider_id and not agent.requirements.is_empty:
            chosen = select(
                agent.name,
                agent.requirements,
                await self._providers.list(),
                default_provider_id,
                self._providers.capabilities,
            )
            return Assignment(
                role, agent, chosen.provider, node_id=node_id, job=job, selection=chosen.reason
            )
        provider_id = (agent.provider_id if agent else None) or default_provider_id
        provider = await self._providers.get(provider_id)
        return Assignment(role, agent, provider, node_id=node_id, job=job)

    async def retier(
        self, lineup: Lineup, tier: ModelTier, default_provider_id: str, why: str = ""
    ) -> Lineup:
        """The same lineup with its executors on the tier a task was routed to."""
        if tier == "default":
            return lineup
        because = f". Routed here: {why}" if why else ""
        assignments = []
        for a in lineup.assignments:
            if a.role in ("agent", "executor"):
                try:
                    moved = await self.assign(
                        a.role,
                        a.agent,
                        default_provider_id,
                        node_id=a.node_id,
                        job=a.job,
                        tier=tier,
                    )
                    a = replace(moved, selection=f"{moved.selection}{because}")
                except AppError:
                    # Keeping the current model must not put local-only work on a remote one.
                    remote = not self._providers.capabilities(a.provider).local
                    local_only = bool(a.agent and a.agent.requirements.local_only)
                    if tier == "local" or (local_only and remote):
                        raise  # Never send work meant to stay local anywhere else.
                    note = f"No connected model meets the {tier} tier{because}"
                    a = replace(a, selection=note)
            assignments.append(a)
        return replace(lineup, assignments=assignments)

    async def _for_tier(
        self, tier: ModelTier, name: str, default_provider_id: str, *, local_only: bool = False
    ) -> tuple[ProviderRecord, str, ModelTier]:
        """The tier's model, or a cheaper tier's when its daily budget is used up.

        Request rates need no choice here: every call waits for a free slot (budgets.py).
        """
        usage = await self._storage.provider_usage(today())
        spent_first: tuple[ProviderRecord, str, ModelTier] | None = None
        note = ""
        for candidate in tiers.from_tier_down(tier):
            try:
                provider, reason = await self._tier_model(
                    candidate, name, default_provider_id, local_only=local_only
                )
            except AppError:
                if candidate == tier:
                    raise
                continue
            budget = used_up(provider, usage.get(provider.id, ProviderUsage()))
            if budget is None:
                return provider, note + reason, candidate
            if spent_first is None:
                spent_first = provider, reason, candidate
                note = f"{provider.name}'s {budget} is used up, so a cheaper tier. "
        assert spent_first is not None  # the tier itself resolved or raised above
        # Nothing cheaper has budget left: the budget check will stop the task and say why.
        return spent_first

    async def next_rung(
        self,
        tier: ModelTier,
        name: str,
        default_provider_id: str,
        tried: frozenset[str],
        *,
        local_only: bool = False,
    ) -> tuple[ModelTier, ProviderRecord] | None:
        """The nearest tier above with a model worth moving failed work to (ADR 0027).

        Skips a model already tried, one whose daily budget is used up and, for work
        that must stay on this machine, one that isn't local.
        """
        usage = await self._storage.provider_usage(today())
        for candidate in tiers.above(tier):
            try:
                provider, _ = await self._tier_model(
                    candidate, name, default_provider_id, local_only=local_only
                )
            except AppError:
                continue
            if provider.id in tried or used_up(provider, usage.get(provider.id, ProviderUsage())):
                continue
            return candidate, provider
        return None

    async def _tier_model(
        self, tier: ModelTier, name: str, default_provider_id: str, *, local_only: bool = False
    ) -> tuple[ProviderRecord, str]:
        project = await self._storage.get_project(project_for_new_rows())
        mapped = project.tier_providers.get(tier) if project else None
        # A project's mapping never overrides "local": not the tier's, not an agent's.
        local_only = local_only or tier == "local"
        passed_over = ""
        if mapped is not None:
            try:
                provider = await self._providers.get(mapped)
            except NotFoundError:
                pass  # The provider was removed; fall back to the tier's requirements.
            else:
                if not local_only or self._providers.capabilities(provider).local:
                    return provider, f"{tier} tier: {provider.name}, set for this project"
                passed_over = f" {provider.name}, set for this project, isn't local."
        required = tiers.REQUIREMENTS[tier]
        if local_only:
            required = required.model_copy(update={"local_only": True})
        chosen = select(
            name,
            required,
            await self._providers.list(),
            default_provider_id,
            self._providers.capabilities,
        )
        return chosen.provider, f"{tier} tier: {chosen.reason}{passed_over}"

    async def independent_reviewer(
        self,
        current: ProviderRecord,
        used: list[ProviderRecord],
        default_provider_id: str,
        *,
        local_only: bool,
    ) -> tuple[ProviderRecord, bool]:
        """A model for reviewing that did not do the work (ADR 0033); False if there is none.

        `used` are the implementers' providers. With `local_only` the choice is local.
        """

        def is_local(record: ProviderRecord) -> bool:
            return self._providers.capabilities(record).local

        def fits(record: ProviderRecord) -> bool:
            return record.model not in models and (not local_only or is_local(record))

        models = {record.model for record in used}
        if fits(current):
            return current, True
        usage = await self._storage.provider_usage(today())
        candidates = [
            record
            for record in await self._providers.list()
            if fits(record) and not used_up(record, usage.get(record.id, ProviderUsage()))
        ]
        if candidates:
            chosen = select(
                "Reviewer",
                ModelRequirements(),
                candidates,
                default_provider_id,
                self._providers.capabilities,
            )
            return chosen.provider, True
        if local_only and not is_local(current):
            current = next((record for record in used if is_local(record)), current)
        return current, current.model not in models

    async def restore(
        self, snapshots: list[RunAgent], edges: list[list[str]], delegation: bool
    ) -> Lineup:
        """The lineup a run started with, from its snapshots (to resume it)."""
        assignments = []
        for snap in snapshots:
            if snap.agent_id is None and snap.role != "agent":
                raise AppError("resume_agent_missing", "This task's agents can't be restored.")
            agent = await self.get(snap.agent_id) if snap.agent_id else None
            provider = await self._providers.get(snap.provider_id)
            assignments.append(
                Assignment(
                    snap.role,
                    agent,
                    provider,
                    node_id=snap.node_id,
                    job=snap.job,
                    selection=snap.selection,
                    tier=snap.tier,
                )
            )
        return Lineup(assignments, edges=[(s, t) for s, t in edges], delegation=delegation)

    # -- internals ------------------------------------------------------------

    async def _save(self, current: AgentRecord | None, data: AgentInput) -> AgentRecord:
        unknown = sorted(set(data.tools) - TOOLS_BY_NAME.keys())
        if unknown:
            raise AppError("unknown_tools", f"Unknown tools: {', '.join(unknown)}.")
        if data.provider_id:
            await self._providers.get(data.provider_id)
        for fallback_id in data.fallback_provider_ids:
            await self._providers.get(fallback_id)
        missing = set(data.skills) - {s.id for s in await self._storage.get_skills(data.skills)}
        if missing:
            raise AppError("unknown_skills", f"Unknown skills: {', '.join(sorted(missing))}.")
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
            description=data.description,
            skills=list(dict.fromkeys(data.skills)),
            requirements=data.requirements,
            params=data.params,
            fallback_provider_ids=list(dict.fromkeys(data.fallback_provider_ids)),
            tier=data.tier,
        )
        return await self._storage.save_agent(record)
