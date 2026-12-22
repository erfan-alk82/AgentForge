"""The product owner: one agent that leads every task of a project (ADR 0021).

When a project names one, each task runs as product owner (plans) -> the task's own
workers -> product owner (accepts). The product owner never changes files itself, and
nothing here loosens the task's approval settings.
"""

from __future__ import annotations

from dataclasses import replace

from agentforge.agent.graph import MAX_STAGES
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agents_service import AgentService, Assignment, Lineup
from agentforge.errors import AppError
from agentforge.models import (
    AgentRecord,
    AgentRole,
    AskLevel,
    ModelRequirements,
    ModelTier,
    ProjectRecord,
)

# Marks a stage as the product owner's. Saved with the run, so a resume recognises it.
JOB_PREFIX = "Product owner:"
INTAKE, ACCEPT = "po-intake", "po-accept"

_TIERS: dict[ModelTier, ModelRequirements] = {
    "local": ModelRequirements(local_only=True),
    "economy": ModelRequirements(max_input_price=1.0),
    "strong": ModelRequirements(tool_calling=True, min_context=128_000),
}
_ASKING: dict[AskLevel, str] = {
    "ask_first": "Keep the plan small and state your assumptions. Every change waits for "
    "the owner's approval.",
    "ask_when_unclear": "If the request is unclear in a way that changes what gets built, plan "
    "only the investigation and put your questions to the owner in the result. Don't guess.",
    "autonomous": "Make reasonable assumptions yourself and record them in the result.",
}
_PLAN = (
    "intake and plan. Work out what the request needs, write a short spec with how to "
    "check it, then plan the steps for the team."
)
_ACCEPT = (
    "final acceptance. Check the work against the request and your spec; send it back if "
    "it falls short."
)


async def lead(
    agents: AgentService,
    project: ProjectRecord,
    lineup: Lineup,
    default_provider_id: str,
) -> Lineup:
    """Put the project's product owner at the start and end of a task's lineup."""
    if project.product_owner_agent_id is None:
        return lineup
    owner = await agents.get(project.product_owner_agent_id)
    plan_job = f"{JOB_PREFIX} {_PLAN} {_ASKING[project.po_ask_level]}"
    accept_job = f"{JOB_PREFIX} {_ACCEPT}"
    if project.po_instructions:
        plan_job += f"\n\nProject instructions:\n{project.po_instructions}"
        accept_job += f"\n\nProject instructions:\n{project.po_instructions}"

    async def stage(role: AgentRole, job: str, node_id: str | None) -> Assignment:
        leader = _as_leader(owner, role)
        requirements = _TIERS.get(project.po_model_tier)
        if requirements is not None:
            leader = leader.model_copy(update={"provider_id": None, "requirements": requirements})
        return await agents.assign(
            role.value, leader, default_provider_id, node_id=node_id, job=job
        )

    if lineup.workflow_id is None:
        workers = [a for a in lineup.assignments if a.role in ("agent", "executor")]
        if not workers:
            raise AppError("team_incomplete", "No agent is assigned to the executor role.")
        worker = workers[0]
        if worker.agent is None:
            chosen = (await agents.get_team()).get(AgentRole.EXECUTOR.value)
            if chosen is None:
                raise AppError("team_incomplete", "No agent is assigned to the executor role.")
            worker = await agents.assign("executor", await agents.get(chosen), default_provider_id)
        elif worker.role != "executor":
            agent = worker.agent.model_copy(update={"role": AgentRole.EXECUTOR})
            worker = replace(worker, role="executor", agent=agent)
        return replace(
            lineup,
            assignments=[
                await stage(AgentRole.PLANNER, plan_job, None),
                worker,
                await stage(AgentRole.REVIEWER, accept_job, None),
            ],
            edges=[("planner", "executor"), ("executor", "reviewer")],
        )

    if len(lineup.assignments) + 2 > MAX_STAGES:
        raise AppError(
            "workflow_too_large",
            f"The product owner adds two steps; use a workflow of {MAX_STAGES - 2} or fewer.",
        )
    keys = [a.key for a in lineup.assignments]
    roots = [k for k in keys if all(target != k for _, target in lineup.edges)]
    leaves = [k for k in keys if all(source != k for source, _ in lineup.edges)]
    return replace(
        lineup,
        assignments=[
            await stage(AgentRole.PLANNER, plan_job, INTAKE),
            *lineup.assignments,
            await stage(AgentRole.REVIEWER, accept_job, ACCEPT),
        ],
        edges=[
            *lineup.edges,
            *((INTAKE, root) for root in roots),
            *((leaf, ACCEPT) for leaf in leaves),
        ],
    )


def restrict(lineup: Lineup) -> Lineup:
    """Reapply the product owner's limits to a lineup restored from a saved run."""
    return replace(
        lineup,
        assignments=[
            replace(a, agent=_as_leader(a.agent, AgentRole(a.role)))
            if a.agent is not None and a.job.startswith(JOB_PREFIX)
            else a
            for a in lineup.assignments
        ],
    )


def _as_leader(agent: AgentRecord, role: AgentRole) -> AgentRecord:
    """The agent as a planner or reviewer, without any tool that changes something."""
    known = (TOOLS_BY_NAME[n] for n in agent.tools if n in TOOLS_BY_NAME)
    tools = [tool.name for tool in known if not tool.requires_approval]
    return agent.model_copy(update={"role": role, "tools": tools})
