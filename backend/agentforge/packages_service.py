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
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from agentforge import agent_evals
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent_evals import EvalResult, run_cases
from agentforge.agents_service import AgentInput, AgentService
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.models import SkillRecord, WorkflowEdge, WorkflowNode, utcnow
from agentforge.packages import MAX_BYTES, EvalCase, Manifest, Opened, open_package
from agentforge.packages_compare import (
    Installed,
    compare_agents,
    compare_skills,
    compare_workflows,
)
from agentforge.packages_export import Exported, ExportRequest, build_package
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


Choice = str  # "keep", "theirs" or "both"
CHOICES = ("keep", "theirs", "both")


@dataclass(frozen=True)
class InstallOptions:
    """What the person decided. Empty: install everything, and overwrite nothing edited."""

    # Keys to take, or None for all. A chosen workflow brings its agents.
    agents: list[str] | None = None
    workflows: list[str] | None = None
    agent_choices: dict[str, Choice] = field(default_factory=dict)
    workflow_choices: dict[str, Choice] = field(default_factory=dict)
    # Model per agent key. Agents not named keep the model they have.
    models: dict[str, str] = field(default_factory=dict)
    source: str = ""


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
                "key": a.key,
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
        "workflows": [{"key": w.key, "name": w.name, "steps": len(w.nodes)} for w in m.workflows],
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
        github_connected: Callable[[], Awaitable[bool]],
    ) -> None:
        self._github_connected = github_connected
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

    async def missing(self, manifest: Manifest) -> list[dict[str, str]]:
        """What the package needs that isn't set up here. Looked up only, never set up."""
        servers = {s.name.casefold(): s for s in await self._storage.list_mcp_servers()}
        found: list[dict[str, str]] = []
        for need in manifest.needs.mcp_servers:
            server = servers.get(need.name.casefold())
            if server is None:
                detail = "Not added"
            elif not server.enabled:
                detail = "Switched off"
            else:
                on = {tool.name for tool in server.tools if tool.mode != "off"}
                off = sorted(set(need.tools) - on)
                if not off:
                    continue
                detail = f"Tools not switched on: {', '.join(off)}"
            found.append({"kind": "MCP server", "name": need.name, "detail": detail})
        uses_github = any(
            TOOLS_BY_NAME[tool].integration == "github"
            for agent in manifest.agents
            for tool in agent.tools
        )
        if uses_github and not await self._github_connected():
            found.append({"kind": "Connection", "name": "GitHub", "detail": "Not connected"})
        return found

    async def installed(self) -> list[dict[str, Any]]:
        records = await self._records()
        result = []
        for record in records.values():
            opened = await self.preview(record["document"])
            result.append(
                {
                    **describe(opened),
                    "missing": await self.missing(opened.manifest),
                    "has_previous": bool(record.get("previous")),
                    "has_source": bool(record.get("source")),
                }
            )
        return sorted(result, key=lambda item: str(item["name"]))

    async def install(
        self,
        document: str,
        digest: str,
        acknowledged: str | None = None,
        options: InstallOptions | None = None,
    ) -> dict[str, Any]:
        options = options or InstallOptions()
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
            # Going back to the version that was installed before was accepted once already.
            going_back = bool(previous) and document == previous.get("previous")
            if previous and previous.get("fingerprint") and not going_back:
                same = opened.signature == "valid" and opened.fingerprint == previous["fingerprint"]
                if not same:
                    raise ConflictError(
                        "package_signer",
                        "The installed version was signed by another key. Remove it first "
                        "if you want to trust this one.",
                    )
            record = await self._write(opened.manifest, previous or {}, options)
            signed = opened.fingerprint if opened.signature == "valid" else None
            record["document"] = document
            record["fingerprint"] = signed or (previous or {}).get("fingerprint")
            record["source"] = options.source or (previous or {}).get("source", "")
            if previous and previous["document"] != document:
                record["previous"] = previous["document"]
            elif previous and previous.get("previous"):
                record["previous"] = previous["previous"]
            records[opened.manifest.name] = record
            await self._storage.set_setting(SETTING, records)
        return {**describe(opened), "missing": await self.missing(opened.manifest)}

    async def _installed(self, record: dict[str, Any]) -> Installed:
        manifest = (await self.preview(record["document"])).manifest
        agents = {a.id: a for a in await self._agents.list()}
        flows = {w.id: w for w in await self._workflows.list()}
        skills = {s.id: s for s in await self._storage.list_skills()}

        def present(kind: str, found: dict[str, Any]) -> dict[str, Any]:
            return {key: found[i] for key, i in record.get(kind, {}).items() if i in found}

        return Installed(
            manifest,
            present("agents", agents),
            present("workflows", flows),
            present("skills", skills),
        )

    async def compare(self, opened: Opened) -> dict[str, Any] | None:
        """What installing this would change; None when the package is not installed."""
        record = (await self._records()).get(opened.manifest.name)
        if record is None:
            return None
        installed = await self._installed(record)
        return {
            "version": installed.manifest.version,
            "agents": [asdict(c) for c in compare_agents(installed, opened.manifest)],
            "workflows": [asdict(c) for c in compare_workflows(installed, opened.manifest)],
            "skills": [asdict(c) for c in compare_skills(installed, opened.manifest)],
        }

    async def previous(self, name: str) -> str:
        record = (await self._records()).get(name)
        if record is None or not record.get("previous"):
            raise NotFoundError("package_no_previous", "There is no earlier version to go back to.")
        return str(record["previous"])

    async def check_update(self, name: str) -> dict[str, Any]:
        """Download the package again from where it came from. Only when asked."""
        record = (await self._records()).get(name)
        if record is None or not record.get("source"):
            raise NotFoundError(
                "package_no_source", "This package wasn't installed from a URL or GitHub path."
            )
        document = await self.fetch(record["source"])
        opened = await self.preview(document)
        current = await self.preview(record["document"])
        return {
            "available": opened.digest != current.digest and opened.manifest.name == name,
            "version": opened.manifest.version,
            "source": record["source"],
        }

    async def _write(
        self, manifest: Manifest, previous: dict[str, Any], options: InstallOptions
    ) -> dict[str, Any]:
        installed = await self._installed(previous) if previous else None
        flows = [
            f for f in manifest.workflows if options.workflows is None or f.key in options.workflows
        ]
        chosen = {a.key for a in manifest.agents}
        if options.agents is not None:
            chosen = set(options.agents) & chosen
        needed = {n.agent for flow in flows for n in flow.nodes} - chosen
        choices = dict(options.agent_choices)
        # An agent brought along by a workflow, and already here, is used as it is.
        for key in needed:
            if installed and key in installed.agents:
                choices.setdefault(key, "keep")
        chosen |= needed
        if not chosen:
            raise AppError("package_empty", "Choose at least one agent or workflow.")
        if options.agents is not None and set(options.agents) - {a.key for a in manifest.agents}:
            raise AppError("package_invalid", "A chosen agent is not in the package.")
        self._require_choices(installed, manifest, chosen, flows, choices, options)

        ids = {kind: dict(previous.get(kind, {})) for kind in ("skills", "agents", "workflows")}
        writing = [a for a in manifest.agents if a.key in chosen and choices.get(a.key) != "keep"]
        await self._write_skills(manifest, writing, installed, choices, ids["skills"])

        evals: dict[str, list[EvalCase]] = {}
        for agent in writing:
            current = installed.agents.get(agent.key) if installed else None
            if choices.get(agent.key) == "both":
                current = None  # yours stays as it is, and is yours from now on
            data = AgentInput(
                name=agent.name,
                role=agent.role,
                provider_id=options.models.get(agent.key)
                or (current.provider_id if current else None),
                instructions=agent.instructions,
                tools=agent.tools,
                max_steps=agent.max_steps,
                description=agent.description,
                skills=[ids["skills"][key] for key in agent.skills],
                requirements=agent.requirements,
                params=agent.params,
                fallback_provider_ids=current.fallback_provider_ids if current else [],
                tier=current.tier if current else "default",
            )
            saved = (
                await self._agents.update(current.id, data)
                if current
                else await self._agents.create(data)
            )
            ids["agents"][agent.key] = saved.id
            evals[saved.id] = list(agent.evals)
        await agent_evals.save(self._storage, evals)

        for flow in flows:
            current_flow = installed.workflows.get(flow.key) if installed else None
            choice = options.workflow_choices.get(flow.key)
            if current_flow and choice == "keep":
                continue
            flow_input = WorkflowInput(
                name=flow.name,
                description=flow.description,
                nodes=[
                    WorkflowNode(id=n.id, agent_id=ids["agents"][n.agent], job=n.job)
                    for n in flow.nodes
                ],
                edges=[WorkflowEdge(source=e.source, target=e.target) for e in flow.edges],
                delegation=flow.delegation,
            )
            saved_flow = (
                await self._workflows.update(current_flow.id, flow_input)
                if current_flow and choice != "both"
                else await self._workflows.create(flow_input)
            )
            ids["workflows"][flow.key] = saved_flow.id
        return ids

    def _require_choices(
        self,
        installed: Installed | None,
        manifest: Manifest,
        chosen: set[str],
        flows: list[Any],
        choices: dict[str, Choice],
        options: InstallOptions,
    ) -> None:
        """Nothing you edited is overwritten unless you said so."""
        if any(c not in CHOICES for c in [*choices.values(), *options.workflow_choices.values()]):
            raise AppError("package_choice", "A choice is keep, theirs or both.")
        if installed is None:
            return
        taken = {flow.key for flow in flows}
        unasked = [
            change.name
            for change in compare_agents(installed, manifest)
            if change.edited and change.fields and change.key in chosen - set(choices)
        ]
        unasked += [
            change.name
            for change in compare_workflows(installed, manifest)
            if change.edited
            and change.fields
            and change.key in taken - set(options.workflow_choices)
        ]
        if unasked:
            raise ConflictError(
                "package_edits",
                f"You changed {', '.join(unasked)} since installing. Choose to keep yours, "
                "take the package's, or keep both.",
            )

    async def _write_skills(
        self,
        manifest: Manifest,
        writing: list[Any],
        installed: Installed | None,
        choices: dict[str, Choice],
        ids: dict[str, str],
    ) -> None:
        wanted = {key for agent in writing for key in agent.skills}
        base = {s.key: s.body for s in installed.manifest.skills} if installed else {}
        for skill in manifest.skills:
            if skill.key not in wanted:
                continue
            current = installed.skills.get(skill.key) if installed else None
            skill_id = current.id if current else uuid.uuid4().hex
            if current and current.body not in (base.get(skill.key), skill.body):
                # An edited skill is only replaced when every agent using it takes the package's.
                users = [a.key for a in manifest.agents if skill.key in a.skills]
                if any(choices.get(key) != "theirs" for key in users):
                    skill_id = uuid.uuid4().hex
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
            ids[skill.key] = skill_id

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
        results: list[EvalResult] = []
        for agent in manifest.agents:
            results += await run_cases(
                self._providers,
                provider_id,
                agent.name,
                agent.instructions,
                agent.params,
                agent.evals,
            )
        return results

    async def export(self, request: ExportRequest) -> Exported:
        """An unsigned package document with the chosen agents, workflows and their skills."""
        return await build_package(request, self._storage, self._agents, self._workflows)

    async def _records(self) -> dict[str, Any]:
        stored = await self._storage.get_setting(SETTING)
        return dict(stored) if isinstance(stored, dict) else {}
