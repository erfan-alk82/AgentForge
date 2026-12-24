"""Installing, evaluating, exporting and removing agent packages (#29).

Installing is two steps on purpose: `preview` shows what the package contains and may
do, and `install` only accepts the exact document that was previewed (by digest).
Nothing a package says is applied to approval settings.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import uuid
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agents_service import AgentInput, AgentService
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.models import SkillRecord, WorkflowEdge, WorkflowNode, utcnow
from agentforge.packages import FORMAT, MAX_BYTES, Manifest, Opened, open_package
from agentforge.provider_service import ProviderService
from agentforge.skill_scan import SkillConfirmationRequired, SkillScan, scan_skill
from agentforge.storage_contract import StorageBackend
from agentforge.workflow_service import WorkflowInput, WorkflowService

SETTING = "agent_packages"
FETCH_TIMEOUT_S = 20.0
REPO_SOURCE = re.compile(
    r"^(?P<repo>[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100})"
    r"(@(?P<ref>[A-Za-z0-9._/-]{1,200}))?:(?P<path>[A-Za-z0-9._/ -]{1,400})$"
)


@dataclass(frozen=True)
class EvalResult:
    agent: str
    name: str
    passed: bool
    detail: str


def describe(opened: Opened) -> dict[str, Any]:
    """Everything the user should see before accepting a package."""
    m = opened.manifest
    scans = _scan_skills(m)
    return {
        "name": m.name,
        "version": m.version,
        "description": m.description,
        "author": m.author,
        "license": m.license,
        "digest": opened.digest,
        "signature": opened.signature,
        "fingerprint": opened.fingerprint,
        "changelog": [entry.model_dump() for entry in m.changelog],
        "agents": [
            {
                "name": a.name,
                "role": a.role.value,
                "description": a.description,
                "instructions": a.instructions,
                "tools": [
                    {"name": t, "requires_approval": TOOLS_BY_NAME[t].requires_approval}
                    for t in a.tools
                ],
                "recommended_permissions": a.permissions.model_dump(),
                "evals": len(a.evals),
            }
            for a in m.agents
        ],
        "skills": [
            {**s.model_dump(), "findings": [asdict(f) for f in scans[s.key].findings]}
            for s in m.skills
        ],
        "needs_acknowledgement": any(s.needs_acknowledgement for s in scans.values()),
        "workflows": [{"name": w.name, "steps": len(w.nodes)} for w in m.workflows],
    }


def _scan_skills(manifest: Manifest) -> dict[str, SkillScan]:
    return {s.key: scan_skill(s.name, s.description, s.body) for s in manifest.skills}


def _require_acknowledgement(opened: Opened, acknowledged: str | None) -> None:
    """A package's digest covers every skill in it, so it is what gets acknowledged."""
    scans = _scan_skills(opened.manifest)
    if acknowledged == opened.digest:
        return
    if not any(scan.needs_acknowledgement for scan in scans.values()):
        return
    findings = [
        {**asdict(finding), "skill": skill.name}
        for skill in opened.manifest.skills
        for finding in scans[skill.key].findings
    ]
    raise SkillConfirmationRequired(
        opened.digest, findings, f"The package “{opened.manifest.name}”"
    )


async def check_public_url(url: str) -> None:
    """Refuse URLs that are not HTTPS or that point into the local network."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise AppError("package_source", "Packages can only be downloaded over https://.")
    try:
        infos = await asyncio.to_thread(
            socket.getaddrinfo, parts.hostname, parts.port or 443, type=socket.SOCK_STREAM
        )
    except OSError as exc:
        raise AppError("package_source", f"Could not resolve {parts.hostname}.") from exc
    for info in infos:
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise AppError("package_source", "That address is on a private or local network.")


class PackageService:
    def __init__(
        self,
        storage: StorageBackend,
        http: httpx.AsyncClient,
        providers: ProviderService,
        agents: AgentService,
        workflows: WorkflowService,
        *,
        raw_base: str,
        index_url: str,
    ) -> None:
        self._storage = storage
        self._http = http
        self._providers = providers
        self._agents = agents
        self._workflows = workflows
        self._raw_base = raw_base.rstrip("/")
        self._index_url = index_url
        self._lock = asyncio.Lock()

    async def fetch(self, source: str) -> str:
        """A package document from an https URL or `owner/repo[@ref]:path` on GitHub."""
        source = source.strip()
        match = REPO_SOURCE.match(source)
        if match:
            ref = match["ref"] or "HEAD"
            if ".." in match["path"].split("/") or ".." in ref.split("/"):
                raise AppError("package_source", "The path can't contain '..'.")
            url = f"{self._raw_base}/{match['repo']}/{ref}/{match['path']}"
        else:
            url = source
        return await self._download(url)

    async def _download(self, url: str) -> str:
        await check_public_url(url)
        data = bytearray()
        try:
            async with self._http.stream(
                "GET", url, timeout=FETCH_TIMEOUT_S, follow_redirects=False
            ) as response:
                if response.status_code != 200:
                    raise AppError(
                        "package_source", f"The server answered HTTP {response.status_code}."
                    )
                async for chunk in response.aiter_bytes():
                    data += chunk
                    if len(data) > MAX_BYTES:
                        raise AppError("package_too_large", "A package can be at most 2 MB.")
        except httpx.HTTPError as exc:
            raise AppError(
                "package_source", f"Could not download the package ({type(exc).__name__})."
            ) from exc
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise AppError("package_invalid", "The package is not UTF-8 text.") from exc

    async def hub(self) -> list[dict[str, str]]:
        """Entries of the configured community index; empty when none is configured."""
        if not self._index_url:
            return []
        try:
            data = json.loads(await self._download(self._index_url))
        except ValueError as exc:
            raise AppError("package_source", "The package index is not valid JSON.") from exc
        items = data.get("packages") if isinstance(data, dict) else None
        return [
            {key: str(item.get(key, ""))[:500] for key in ("name", "description", "url")}
            for item in (items if isinstance(items, list) else [])[:500]
            if isinstance(item, dict) and item.get("name") and item.get("url")
        ]

    async def preview(self, document: str) -> Opened:
        return await asyncio.to_thread(open_package, document)

    async def installed(self) -> list[dict[str, Any]]:
        records = await self._records()
        result = []
        for record in records.values():
            opened = await self.preview(record["document"])
            result.append(describe(opened))
        return sorted(result, key=lambda item: str(item["name"]))

    async def install(
        self, document: str, digest: str, acknowledged: str | None = None
    ) -> dict[str, Any]:
        opened = await self.preview(document)
        if opened.digest != digest:
            raise ConflictError(
                "package_changed", "This is not the package you reviewed. Preview it again."
            )
        if opened.signature == "invalid":
            raise AppError(
                "package_signature", "The package's signature is invalid. It was not installed."
            )
        _require_acknowledgement(opened, acknowledged)
        async with self._lock:
            records = await self._records()
            previous = records.get(opened.manifest.name)
            if previous and previous.get("fingerprint"):
                same = opened.signature == "valid" and opened.fingerprint == previous["fingerprint"]
                if not same:
                    raise ConflictError(
                        "package_signer",
                        "The installed version was signed by another key. Remove it first "
                        "if you want to trust this one.",
                    )
            record = await self._write(opened.manifest, previous or {})
            record["document"] = document
            record["fingerprint"] = opened.fingerprint if opened.signature == "valid" else None
            records[opened.manifest.name] = record
            await self._storage.set_setting(SETTING, records)
        return describe(opened)

    async def _write(self, manifest: Manifest, previous: dict[str, Any]) -> dict[str, Any]:
        known_skills = {s.id for s in await self._storage.list_skills()}
        skill_ids: dict[str, str] = {}
        for skill in manifest.skills:
            existing = previous.get("skills", {}).get(skill.key)
            skill_id = existing if existing in known_skills else uuid.uuid4().hex
            await self._storage.save_skill(
                SkillRecord(
                    id=skill_id,
                    name=skill.name,
                    description=skill.description,
                    body=skill.body,
                    source="package",
                    installed_at=utcnow(),
                    author=manifest.author or None,
                    license=manifest.license or None,
                )
            )
            skill_ids[skill.key] = skill_id

        known_agents = {a.id for a in await self._agents.list()}
        agent_ids: dict[str, str] = {}
        for agent in manifest.agents:
            data = AgentInput(
                name=agent.name,
                role=agent.role,
                provider_id=None,
                instructions=agent.instructions,
                tools=agent.tools,
                max_steps=agent.max_steps,
                description=agent.description,
                skills=[skill_ids[key] for key in agent.skills],
                requirements=agent.requirements,
                params=agent.params,
            )
            existing = previous.get("agents", {}).get(agent.key)
            saved = (
                await self._agents.update(existing, data)
                if existing in known_agents
                else await self._agents.create(data)
            )
            agent_ids[agent.key] = saved.id

        known_flows = {w.id for w in await self._workflows.list()}
        flow_ids: dict[str, str] = {}
        for flow in manifest.workflows:
            flow_input = WorkflowInput(
                name=flow.name,
                description=flow.description,
                nodes=[
                    WorkflowNode(id=n.id, agent_id=agent_ids[n.agent], job=n.job)
                    for n in flow.nodes
                ],
                edges=[WorkflowEdge(source=e.source, target=e.target) for e in flow.edges],
                delegation=flow.delegation,
            )
            existing = previous.get("workflows", {}).get(flow.key)
            saved_flow = (
                await self._workflows.update(existing, flow_input)
                if existing in known_flows
                else await self._workflows.create(flow_input)
            )
            flow_ids[flow.key] = saved_flow.id
        return {"skills": skill_ids, "agents": agent_ids, "workflows": flow_ids}

    async def remove(self, name: str) -> None:
        """Delete the package and the workflows, agents and skills it created."""
        async with self._lock:
            records = await self._records()
            record = records.get(name)
            if record is None:
                raise NotFoundError("package_not_found", "That package is not installed.")
            own_agents = set(record["agents"].values())
            own_flows = set(record["workflows"].values())
            # Refuse before deleting anything if an agent is still needed elsewhere.
            team = set((await self._agents.get_team()).values())
            flows = await self._workflows.list()
            for agent in await self._agents.list():
                if agent.id not in own_agents:
                    continue
                if agent.id in team:
                    raise ConflictError(
                        "agent_in_team",
                        f"{agent.name} fills a team role. Assign another agent first.",
                    )
                used = [w.name for w in flows if w.id not in own_flows and agent.id in w.agent_ids]
                if used:
                    raise ConflictError(
                        "agent_in_workflow",
                        f"{agent.name} is used in {', '.join(used)}. Remove it there first.",
                    )
            for flow in flows:
                if flow.id in own_flows:
                    await self._workflows.delete(flow.id)
            for agent in await self._agents.list():
                if agent.id in own_agents:
                    await self._agents.delete(agent.id)
            for skill_id in record["skills"].values():
                await self._storage.delete_skill(skill_id)
                await self._storage.delete_skill_versions(skill_id)
            del records[name]
            await self._storage.set_setting(SETTING, records)

    async def evaluate(self, name: str, provider_id: str) -> list[EvalResult]:
        """Run the package's evaluation tests with one of the user's models. No tools."""
        record = (await self._records()).get(name)
        if record is None:
            raise NotFoundError("package_not_found", "That package is not installed.")
        manifest = (await self.preview(record["document"])).manifest
        results = []
        for agent in manifest.agents:
            for case in agent.evals:
                reply = await self._providers.try_prompt(
                    provider_id, case.prompt, agent.instructions, agent.params
                )
                if not reply.ok:
                    results.append(EvalResult(agent.name, case.name, False, reply.message))
                    continue
                text = reply.message.casefold()
                missing = [s for s in case.expect if s.casefold() not in text]
                unwanted = [s for s in case.reject if s.casefold() in text]
                problems = [f"missing “{s}”" for s in missing]
                problems += [f"should not say “{s}”" for s in unwanted]
                results.append(
                    EvalResult(agent.name, case.name, not problems, "; ".join(problems) or "passed")
                )
        return results

    async def export(self, name: str, version: str, description: str, agent_ids: list[str]) -> str:
        """An unsigned package document containing the given agents and their skills."""
        agents, skills = [], {}
        for index, agent_id in enumerate(dict.fromkeys(agent_ids), start=1):
            agent = await self._agents.get(agent_id)
            keys = []
            for skill in await self._storage.get_skills(agent.skills):
                key = f"skill-{skill.id[:12].lower()}"
                keys.append(key)
                skills[key] = {
                    "key": key,
                    "name": skill.name[:60],
                    "description": skill.description[:500],
                    "body": skill.body,
                }
            agents.append(
                {
                    "key": f"agent-{index}",
                    "name": agent.name,
                    "role": agent.role.value,
                    "description": agent.description,
                    "instructions": agent.instructions,
                    "tools": agent.tools,
                    "max_steps": agent.max_steps,
                    "requirements": agent.requirements.model_dump(),
                    "params": agent.params.model_dump(exclude_defaults=True),
                    "skills": keys,
                }
            )
        document = json.dumps(
            {
                "format": FORMAT,
                "name": name,
                "version": version,
                "description": description,
                "agents": agents,
                "skills": list(skills.values()),
            },
            indent=2,
            ensure_ascii=False,
        )
        await self.preview(document)  # what we export must be installable
        return document

    async def _records(self) -> dict[str, Any]:
        stored = await self._storage.get_setting(SETTING)
        return dict(stored) if isinstance(stored, dict) else {}
