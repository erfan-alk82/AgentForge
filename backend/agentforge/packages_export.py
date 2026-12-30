"""Turning installed agents and workflows into a package document (#196).

Only what a package may hold is copied: no provider, key, approval setting or memory. Keys come
from names and lists are sorted, so a small change to an agent gives a small change to the file.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from agentforge import agent_evals
from agentforge.agent.policy import redact
from agentforge.agents_service import AgentService
from agentforge.errors import AppError
from agentforge.models import AgentRecord, SkillRecord, WorkflowRecord
from agentforge.packages import FORMAT, MAX_BYTES, open_package
from agentforge.storage_contract import StorageBackend
from agentforge.workflow_service import WorkflowService

MAX_AGENTS = 20
MAX_SKILLS = 40
MAX_WORKFLOWS = 10

_PRIVATE_ADDRESS = re.compile(
    r"(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|127\.0)\.\d{1,3}\.\d{1,3}"
    r"|\blocalhost\b|\b[\w-]+\.(?:local|internal|lan)\b",
    re.IGNORECASE,
)
_LOCAL_PATH = re.compile(r"\b[A-Za-z]:\\[^\s\"']+|(?<![\w.:/])/(?:home|Users)/[\w.-]+")


@dataclass(frozen=True)
class ExportRequest:
    name: str
    agent_ids: list[str] = field(default_factory=list)
    workflow_ids: list[str] = field(default_factory=list)
    version: str = "1.0.0"
    description: str = ""
    author: str = ""
    license: str = ""
    changelog: str = ""
    mcp_server_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Exported:
    document: str
    agents: list[str]
    workflows: list[str]
    skills: list[str]
    # What looks private in the text that travels: (where, what kind). A hint, not a guarantee.
    warnings: list[dict[str, str]]


def _keys(names: list[tuple[str, str]], fallback: str) -> dict[str, str]:
    """A readable key per id, from its name. Ids with equal names are numbered."""
    keys: dict[str, str] = {}
    used: set[str] = set()
    for item_id, name in sorted(names, key=lambda item: (item[1].casefold(), item[0])):
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50] or fallback
        key, number = base, 2
        while key in used:
            key, number = f"{base}-{number}", number + 1
        used.add(key)
        keys[item_id] = key
    return keys


def _limit(found: int, limit: int, what: str) -> None:
    if found > limit:
        raise AppError(
            "package_limit",
            f"A package holds at most {limit} {what}; this would need {found}. Choose fewer.",
        )


def find_private_text(where: str, text: str) -> list[dict[str, str]]:
    checks = (
        ("something like a key or password", redact(text) != text),
        ("a private address", bool(_PRIVATE_ADDRESS.search(text))),
        ("a path on this computer", bool(_LOCAL_PATH.search(text))),
    )
    return [{"where": where, "what": what} for what, found in checks if found]


def _agent_entry(agent: AgentRecord, key: str, skills: list[str]) -> dict[str, Any]:
    return {
        "key": key,
        "name": agent.name,
        "role": agent.role.value,
        "description": agent.description,
        "instructions": agent.instructions,
        "tools": agent.tools,
        "max_steps": agent.max_steps,
        "requirements": agent.requirements.model_dump(mode="json"),
        "params": agent.params.model_dump(mode="json", exclude_defaults=True),
        "skills": skills,
    }


def _workflow_entry(flow: WorkflowRecord, key: str, agent_keys: dict[str, str]) -> dict[str, Any]:
    # Canvas ids may hold capitals, which a package key may not.
    node_ids = _keys([(node.id, node.id) for node in flow.nodes], "step")
    return {
        "key": key,
        "name": flow.name,
        "description": flow.description,
        "delegation": flow.delegation,
        "nodes": [
            {"id": node_ids[n.id], "agent": agent_keys[n.agent_id], "job": n.job}
            for n in flow.nodes
        ],
        "edges": sorted(
            ({"source": node_ids[e.source], "target": node_ids[e.target]} for e in flow.edges),
            key=lambda edge: (edge["source"], edge["target"]),
        ),
    }


async def _needed(storage: StorageBackend, ids: list[str]) -> list[dict[str, Any]]:
    """Only names: a server's command, arguments and environment can hold keys."""
    servers = {server.id: server for server in await storage.list_mcp_servers()}
    if unknown := [i for i in ids if i not in servers]:
        raise AppError("mcp_server_not_found", f"MCP server {unknown[0]} does not exist.", 404)
    return [
        {
            "name": servers[i].name[:60],
            "tools": sorted(t.name for t in servers[i].tools if t.mode != "off")[:100],
        }
        for i in dict.fromkeys(ids)
    ]


async def build_package(
    request: ExportRequest,
    storage: StorageBackend,
    agents: AgentService,
    workflows: WorkflowService,
) -> Exported:
    flows = [await workflows.get(i) for i in dict.fromkeys(request.workflow_ids)]
    wanted = [*request.agent_ids, *(n.agent_id for flow in flows for n in flow.nodes)]
    records = [await agents.get(i) for i in dict.fromkeys(wanted)]
    if not records:
        raise AppError("package_empty", "Choose at least one agent or workflow.")
    _limit(len(records), MAX_AGENTS, "agents")
    _limit(len(flows), MAX_WORKFLOWS, "workflows")

    skill_records: dict[str, SkillRecord] = {}
    for agent in records:
        for skill in await storage.get_skills(agent.skills):
            skill_records[skill.id] = skill
    _limit(len(skill_records), MAX_SKILLS, "skills")

    agent_keys = _keys([(a.id, a.name) for a in records], "agent")
    skill_keys = _keys([(s.id, s.name) for s in skill_records.values()], "skill")
    flow_keys = _keys([(f.id, f.name) for f in flows], "workflow")

    evals = await agent_evals.stored(storage)
    entries = []
    for a in records:
        entry = _agent_entry(
            a, agent_keys[a.id], [skill_keys[i] for i in a.skills if i in skill_keys]
        )
        if evals.get(a.id):
            entry["evals"] = [case.model_dump() for case in evals[a.id]]
        entries.append(entry)
    agent_entries = sorted(entries, key=lambda entry: entry["key"])
    skill_entries = sorted(
        (
            {
                "key": skill_keys[s.id],
                "name": s.name[:60],
                "description": s.description[:500],
                "body": s.body,
            }
            for s in skill_records.values()
        ),
        key=lambda entry: entry["key"],
    )
    flow_entries = sorted(
        (_workflow_entry(f, flow_keys[f.id], agent_keys) for f in flows),
        key=lambda entry: entry["key"],
    )
    manifest: dict[str, Any] = {
        "format": FORMAT,
        "name": request.name,
        "version": request.version,
        "description": request.description,
    }
    if request.author:
        manifest["author"] = request.author
    if request.license:
        manifest["license"] = request.license
    if request.changelog:
        manifest["changelog"] = [{"version": request.version, "notes": request.changelog}]
    manifest["agents"] = agent_entries
    manifest["skills"] = skill_entries
    if flow_entries:
        manifest["workflows"] = flow_entries

    if request.mcp_server_ids:
        manifest["needs"] = {"mcp_servers": await _needed(storage, request.mcp_server_ids)}

    document = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    if len(document.encode("utf-8")) > MAX_BYTES:
        raise AppError("package_too_large", "A package can be at most 2 MB. Choose fewer.")
    open_package(document)  # what we export must be installable

    warnings = find_private_text("description", request.description)
    for agent_entry in agent_entries:
        cases = json.dumps(agent_entry.get("evals", []), ensure_ascii=False)
        text = f"{agent_entry['description']}\n{agent_entry['instructions']}\n{cases}"
        warnings += find_private_text(f"agent {agent_entry['name']}", text)
    for skill_entry in skill_entries:
        text = f"{skill_entry['description']}\n{skill_entry['body']}"
        warnings += find_private_text(f"skill {skill_entry['name']}", text)
    for flow in flows:
        jobs = "\n".join([flow.description, *(n.job for n in flow.nodes)])
        warnings += find_private_text(f"workflow {flow.name}", jobs)
    return Exported(
        document,
        [a["name"] for a in agent_entries],
        [f["name"] for f in flow_entries],
        [s["name"] for s in skill_entries],
        warnings,
    )
