"""What installing a package version would change, and whose edits it would touch (#197).

"Edited" means the installed item differs from what the installed version wrote. The model an
agent uses is the person's own choice: it is never compared and never overwritten.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agentforge.models import AgentRecord, SkillRecord, WorkflowRecord
from agentforge.packages import Manifest, PackagedAgent, PackagedWorkflow


@dataclass(frozen=True)
class Change:
    key: str
    name: str
    status: str  # new, changed, unchanged or removed
    edited: bool = False
    fields: list[str] = field(default_factory=list)
    added_tools: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Installed:
    """What is in the project now, of one installed package."""

    manifest: Manifest
    agents: dict[str, AgentRecord]  # by package key
    workflows: dict[str, WorkflowRecord]  # by package key
    skills: dict[str, SkillRecord]  # by package key


def _agent_values(agent: PackagedAgent, manifest: Manifest) -> dict[str, Any]:
    bodies = {skill.key: skill.body for skill in manifest.skills}
    return {
        "name": agent.name,
        "role": agent.role.value,
        "description": agent.description,
        "instructions": agent.instructions,
        "tools": sorted(agent.tools),
        "max steps": agent.max_steps,
        "requirements": agent.requirements.model_dump(mode="json"),
        "settings": agent.params.model_dump(mode="json", exclude_defaults=True),
        "skills": sorted(bodies[key] for key in agent.skills),
    }


def _record_values(agent: AgentRecord, skills: dict[str, SkillRecord]) -> dict[str, Any]:
    return {
        "name": agent.name,
        "role": agent.role.value,
        "description": agent.description,
        "instructions": agent.instructions,
        "tools": sorted(agent.tools),
        "max steps": agent.max_steps,
        "requirements": agent.requirements.model_dump(mode="json"),
        "settings": agent.params.model_dump(mode="json", exclude_defaults=True),
        "skills": sorted(skills[i].body for i in agent.skills if i in skills),
    }


def _different(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    return [name for name in left if left[name] != right[name]]


def _flow_values(flow: PackagedWorkflow, manifest: Manifest) -> dict[str, Any]:
    names = {agent.key: agent.name for agent in manifest.agents}
    return {
        "name": flow.name,
        "description": flow.description,
        "delegation": flow.delegation,
        "steps": sorted((names[n.agent], n.job) for n in flow.nodes),
        "connections": len(flow.edges),
    }


def _flow_record_values(flow: WorkflowRecord, agents: dict[str, AgentRecord]) -> dict[str, Any]:
    names = {agent.id: agent.name for agent in agents.values()}
    return {
        "name": flow.name,
        "description": flow.description,
        "delegation": flow.delegation,
        "steps": sorted((names.get(n.agent_id, n.agent_id), n.job) for n in flow.nodes),
        "connections": len(flow.edges),
    }


def compare_agents(installed: Installed, new: Manifest) -> list[Change]:
    base = {agent.key: agent for agent in installed.manifest.agents}
    skills = {record.id: record for record in installed.skills.values()}
    changes = []
    for agent in new.agents:
        current = installed.agents.get(agent.key)
        if current is None:
            changes.append(Change(agent.key, agent.name, "new", added_tools=sorted(agent.tools)))
            continue
        mine = _record_values(current, skills)
        theirs = _agent_values(agent, new)
        fields = _different(mine, theirs)
        before = base.get(agent.key)
        edited = before is not None and mine != _agent_values(before, installed.manifest)
        changes.append(
            Change(
                agent.key,
                current.name,
                "changed" if fields else "unchanged",
                edited,
                fields,
                sorted(set(agent.tools) - set(current.tools)),
            )
        )
    kept = {agent.key for agent in new.agents}
    changes += [
        Change(key, record.name, "removed")
        for key, record in installed.agents.items()
        if key not in kept
    ]
    return changes


def compare_workflows(installed: Installed, new: Manifest) -> list[Change]:
    base = {flow.key: flow for flow in installed.manifest.workflows}
    changes = []
    for flow in new.workflows:
        current = installed.workflows.get(flow.key)
        if current is None:
            changes.append(Change(flow.key, flow.name, "new"))
            continue
        mine = _flow_record_values(current, installed.agents)
        fields = _different(mine, _flow_values(flow, new))
        before = base.get(flow.key)
        edited = before is not None and mine != _flow_values(before, installed.manifest)
        changes.append(
            Change(flow.key, current.name, "changed" if fields else "unchanged", edited, fields)
        )
    return changes


def compare_skills(installed: Installed, new: Manifest) -> list[Change]:
    """Skills on their own lines: they change what an agent is told, so they should stand out."""
    base = {skill.key: skill for skill in installed.manifest.skills}
    changes = []
    for skill in new.skills:
        current = installed.skills.get(skill.key)
        if current is None:
            changes.append(Change(skill.key, skill.name, "new"))
            continue
        theirs = {"name": skill.name, "description": skill.description, "instructions": skill.body}
        fields = _different(
            {
                "name": current.name,
                "description": current.description,
                "instructions": current.body,
            },
            theirs,
        )
        before = base.get(skill.key)
        edited = before is not None and current.body != before.body
        status = "changed" if fields else "unchanged"
        changes.append(Change(skill.key, current.name, status, edited, fields))
    kept = {skill.key for skill in new.skills}
    changes += [
        Change(key, record.name, "removed")
        for key, record in installed.skills.items()
        if key not in kept
    ]
    return changes
