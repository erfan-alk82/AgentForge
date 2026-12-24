"""Exporting a project's data to one JSON file, and importing such a file (#27, ADR 0040).

An export never contains credentials. An imported file is untrusted: it is size-bounded and
validated, its skills go through the security scan, every record gets a new id (so nothing is
overwritten) and everything is saved in one transaction.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from dataclasses import asdict
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from agentforge import __version__
from agentforge.agent.graph import MAX_STAGES
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agents_service import TEAM_SETTING, AgentService
from agentforge.errors import AppError
from agentforge.identity import current_scope, scoped_key
from agentforge.models import (
    AgentRecord,
    AgentRole,
    ChatMessageRecord,
    ChatRecord,
    ImportBundle,
    ModelParams,
    ModelRequirements,
    ModelTier,
    RunAgent,
    RunEvent,
    RunMode,
    RunRecord,
    RunStatus,
    SkillRecord,
    WorkflowEdge,
    WorkflowNode,
    WorkflowRecord,
    utcnow,
)
from agentforge.projects import ProjectService
from agentforge.skill_scan import SkillConfirmationRequired, scan_skill
from agentforge.skills_service import slugify
from agentforge.storage_contract import StorageBackend
from agentforge.workflow_service import DEFAULT_SETTING, WorkflowService, check_graph

FORMAT = "agentforge-export"
FORMAT_VERSION = 1
MAX_BYTES = 50 * 1024 * 1024
MAX_CHATS = 2000
MAX_RUNS = 2000
MAX_EVENTS_PER_RUN = 20_000
LEFT_OUT = (
    "Model providers and their API keys",
    "GitHub tokens and MCP servers",
    "Users, password hashes, sessions and the encryption key",
    "Approval defaults (what may run without asking)",
    "Running tasks and the checkpoints that resume them",
    "Workspaces, memory, specifications, tasks and the audit log",
)


class _Doc(BaseModel):
    model_config = ConfigDict(extra="forbid")


Id = Field(min_length=1, max_length=100)


class SkillDoc(_Doc):
    id: str = Id
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=4000)
    body: str = Field(max_length=200_000)
    author: str | None = Field(default=None, max_length=200)
    license: str | None = Field(default=None, max_length=200)


class AgentDoc(_Doc):
    id: str = Id
    name: str = Field(min_length=1, max_length=200)
    role: AgentRole
    instructions: str = Field(default="", max_length=20_000)
    tools: list[str] = Field(default_factory=list, max_length=100)
    max_steps: int = Field(default=25, ge=1, le=100)
    description: str = Field(default="", max_length=2000)
    skills: list[str] = Field(default_factory=list, max_length=50)
    requirements: ModelRequirements = Field(default_factory=ModelRequirements)
    params: ModelParams = Field(default_factory=ModelParams)
    tier: ModelTier = "default"


class WorkflowDoc(_Doc):
    id: str = Id
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    nodes: list[WorkflowNode] = Field(min_length=1, max_length=MAX_STAGES)
    edges: list[WorkflowEdge] = Field(default_factory=list, max_length=64)
    delegation: bool = True


class MessageDoc(_Doc):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1_000_000)
    created_at: AwareDatetime
    input_tokens: int = Field(default=0, ge=0, le=10**12)
    output_tokens: int = Field(default=0, ge=0, le=10**12)


class ChatDoc(_Doc):
    title: str = Field(max_length=500)
    provider_id: str = Field(max_length=100)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    messages: list[MessageDoc] = Field(default_factory=list, max_length=20_000)


class EventDoc(_Doc):
    type: str = Field(min_length=1, max_length=100)
    data: dict[str, Any]
    created_at: AwareDatetime


class RunDoc(_Doc):
    id: str = Id
    task: str = Field(max_length=200_000)
    provider_id: str = Field(max_length=100)
    workspace: str = Field(max_length=4000)
    mode: RunMode
    status: Literal["completed", "failed", "cancelled"]
    result: str | None = Field(default=None, max_length=1_000_000)
    error: str | None = Field(default=None, max_length=100_000)
    created_at: AwareDatetime
    updated_at: AwareDatetime
    input_tokens: int = Field(default=0, ge=0, le=10**12)
    output_tokens: int = Field(default=0, ge=0, le=10**12)
    agents: list[RunAgent] = Field(default_factory=list, max_length=50)
    parent_run_id: str | None = Field(default=None, max_length=100)
    context_run_ids: list[str] = Field(default_factory=list, max_length=50)
    workflow_name: str | None = Field(default=None, max_length=200)
    files: list[str] = Field(default_factory=list, max_length=500)
    edges: list[list[str]] = Field(default_factory=list, max_length=200)
    events: list[EventDoc] = Field(default_factory=list, max_length=MAX_EVENTS_PER_RUN)


class SettingsDoc(_Doc):
    team: dict[AgentRole, str] = Field(default_factory=dict)
    default_workflow: str | None = Field(default=None, max_length=100)


class ExportDoc(_Doc):
    format: Literal["agentforge-export"]
    version: Literal[1]
    app_version: str = Field(max_length=40)
    exported_at: AwareDatetime
    left_out: list[str] = Field(default_factory=list, max_length=20)
    # History was cut to the newest entries.
    truncated: bool = False
    settings: SettingsDoc = Field(default_factory=SettingsDoc)
    skills: list[SkillDoc] = Field(default_factory=list, max_length=1000)
    agents: list[AgentDoc] = Field(default_factory=list, max_length=500)
    workflows: list[WorkflowDoc] = Field(default_factory=list, max_length=500)
    chats: list[ChatDoc] = Field(default_factory=list, max_length=MAX_CHATS)
    runs: list[RunDoc] = Field(default_factory=list, max_length=MAX_RUNS)


class ImportResult(BaseModel):
    skills: int = 0
    skills_already_there: int = 0
    agents: int = 0
    workflows: int = 0
    chats: int = 0
    runs: int = 0
    settings_replaced: bool = False


def _invalid(message: str) -> AppError:
    return AppError("import_invalid", message)


def _no_constants(name: str) -> None:
    raise ValueError(f"{name} is not allowed")


def _check_text(value: Any) -> None:
    """Refuse text a database can't store (NUL, unpaired surrogates)."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if "\x00" in item:
                raise ValueError("text contains a NUL character")
            item.encode("utf-8")  # raises on an unpaired surrogate
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def parse(document: str) -> ExportDoc:
    try:
        data = json.loads(document, parse_constant=_no_constants)
        _check_text(data)
    except (ValueError, RecursionError) as exc:
        raise _invalid("The file is not a JSON document AgentForge can read.") from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise _invalid("This is not an AgentForge export.")
    if data.get("version") != FORMAT_VERSION:
        raise _invalid("This export was made by a different version and can't be imported.")
    try:
        doc = ExportDoc.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise _invalid(f"The export is not valid at {where}: {first['msg']}.") from exc
    _check_references(doc)
    return doc


def _check_references(doc: ExportDoc) -> None:
    for label, items in (
        ("skill", doc.skills),
        ("agent", doc.agents),
        ("workflow", doc.workflows),
        ("run", doc.runs),
    ):
        ids = [item.id for item in items]
        if len(set(ids)) != len(ids):
            raise _invalid(f"Two {label}s in the file have the same id.")
    skills = {skill.id for skill in doc.skills}
    agents = {agent.id for agent in doc.agents}
    for agent in doc.agents:
        if set(agent.tools) - TOOLS_BY_NAME.keys():
            raise _invalid(f"The agent “{agent.name}” uses a tool AgentForge doesn't have.")
        if set(agent.skills) - skills:
            raise _invalid(f"The agent “{agent.name}” uses a skill that isn't in the file.")
    for flow in doc.workflows:
        if any(node.agent_id not in agents for node in flow.nodes):
            raise _invalid(f"The workflow “{flow.name}” uses an agent that isn't in the file.")
        if any(len(node.job) > 4000 for node in flow.nodes):
            raise _invalid(f"A step of the workflow “{flow.name}” is too long.")
        check_graph(flow.nodes, flow.edges)


def _is_admin() -> bool:
    scope = current_scope.get()
    return scope is None or scope.is_admin


def _new_id() -> str:
    return uuid.uuid4().hex


class DataTransferService:
    def __init__(
        self,
        storage: StorageBackend,
        agents: AgentService,
        workflows: WorkflowService,
        projects: ProjectService,
    ) -> None:
        self._storage = storage
        self._agents = agents
        self._workflows = workflows
        self._projects = projects
        self._lock = asyncio.Lock()

    # -- export ----------------------------------------------------------------

    async def export(self, *, history: bool = True) -> str:
        """The current project's configuration and, with `history`, its chats and runs."""
        skills = await self._storage.list_skills()
        known = {skill.id for skill in skills}
        chats, runs, truncated = [], [], False
        if history:
            chats, chats_cut = await self._export_chats()
            runs, runs_cut = await self._export_runs()
            truncated = chats_cut or runs_cut
        try:
            doc = ExportDoc(
                format=FORMAT,
                version=FORMAT_VERSION,
                app_version=__version__,
                exported_at=utcnow(),
                left_out=list(LEFT_OUT),
                truncated=truncated,
                settings=SettingsDoc(
                    team=await self._agents.get_team(),
                    default_workflow=await self._workflows.default_id(),
                ),
                skills=[
                    SkillDoc.model_validate(s.model_dump(include=set(SkillDoc.model_fields)))
                    for s in skills
                ],
                agents=[
                    AgentDoc.model_validate(
                        {
                            **a.model_dump(include=set(AgentDoc.model_fields)),
                            "skills": [s for s in a.skills if s in known],
                        }
                    )
                    for a in await self._agents.list()
                ],
                workflows=[
                    WorkflowDoc.model_validate(w.model_dump(include=set(WorkflowDoc.model_fields)))
                    for w in await self._workflows.list()
                ],
                chats=chats,
                runs=runs,
            )
        except ValidationError as exc:
            where = ".".join(str(part) for part in exc.errors()[0]["loc"])
            raise AppError("export_too_large", f"Could not export: {where} is too large.") from exc
        document = await asyncio.to_thread(doc.model_dump_json, indent=1)
        if len(document.encode("utf-8")) > MAX_BYTES:
            raise AppError(
                "export_too_large",
                "The export is over 50 MB. Export without history, or delete old history first.",
            )
        return document

    async def _export_chats(self) -> tuple[list[ChatDoc], bool]:
        records = await self._storage.list_chats(MAX_CHATS + 1)
        docs = []
        for chat in records[:MAX_CHATS]:
            messages = [
                MessageDoc.model_validate(m.model_dump(include=set(MessageDoc.model_fields)))
                for m in await self._storage.list_chat_messages(chat.id)
            ]
            docs.append(
                ChatDoc(
                    title=chat.title,
                    provider_id=chat.provider_id,
                    created_at=chat.created_at,
                    updated_at=chat.updated_at,
                    messages=messages,
                )
            )
        return docs, len(records) > MAX_CHATS

    async def _export_runs(self) -> tuple[list[RunDoc], bool]:
        records = await self._storage.list_runs(MAX_RUNS + 1)
        truncated = len(records) > MAX_RUNS
        docs = []
        fields = set(RunDoc.model_fields) - {"events", "status"}
        for run in records[:MAX_RUNS]:
            # A teammate's transcript stays theirs unless the project shares transcripts.
            if not run.status.is_terminal or not await self._projects.sees_transcript(run):
                continue
            events = await self._storage.list_events(run.id)
            truncated = truncated or len(events) > MAX_EVENTS_PER_RUN
            docs.append(
                RunDoc.model_validate(
                    {
                        **run.model_dump(include=fields),
                        "status": run.status.value,
                        "events": [
                            e.model_dump(include=set(EventDoc.model_fields))
                            for e in events[-MAX_EVENTS_PER_RUN:]
                        ],
                    }
                )
            )
        return docs, truncated

    # -- import ----------------------------------------------------------------

    async def import_document(
        self, document: str, *, apply_settings: bool = False, acknowledged: str | None = None
    ) -> ImportResult:
        """Add a file's contents to the current project: all of it, or nothing."""
        doc = await asyncio.to_thread(parse, document)
        # Agents and skills are shared by every project, so only an admin adds them.
        if (doc.agents or doc.skills) and not _is_admin():
            raise AppError(
                "import_forbidden",
                "This file has agents or skills, which all projects share. Ask an admin.",
                403,
            )
        async with self._lock:
            result = ImportResult()
            bundle = ImportBundle()
            skill_ids = await self._plan_skills(doc, bundle, result)
            digest = hashlib.sha256(document.encode("utf-8")).hexdigest()
            _require_acknowledgement(bundle.skills, digest, acknowledged)
            agent_ids = _plan_agents(doc, bundle, skill_ids)
            flow_ids = _plan_workflows(doc, bundle, agent_ids)
            _plan_chats(doc, bundle)
            _plan_runs(doc, bundle, agent_ids, flow_ids)
            if apply_settings:
                self._plan_settings(doc, bundle, agent_ids, flow_ids, result)
            await self._storage.import_data(bundle)
        result.agents = len(bundle.agents)
        result.workflows = len(bundle.workflows)
        result.chats = len(bundle.chats)
        result.runs = len(bundle.runs)
        return result

    async def _plan_skills(
        self, doc: ExportDoc, bundle: ImportBundle, result: ImportResult
    ) -> dict[str, str]:
        existing = {skill.id: skill for skill in await self._storage.list_skills()}
        same = {(s.name, s.description, s.body): s.id for s in existing.values()}
        taken = set(existing)
        ids: dict[str, str] = {}
        for skill in doc.skills:
            found = same.get((skill.name, skill.description, skill.body))
            if found is not None:
                ids[skill.id] = found
                result.skills_already_there += 1
                continue
            base = slugify(skill.name)
            new_id, number = base, 2
            while new_id in taken:
                new_id, number = f"{base[:55]}-{number}", number + 1
            taken.add(new_id)
            ids[skill.id] = new_id
            bundle.skills.append(
                SkillRecord(
                    id=new_id,
                    name=skill.name,
                    description=skill.description,
                    body=skill.body,
                    source="custom",
                    installed_at=utcnow(),
                    author=skill.author,
                    license=skill.license,
                )
            )
        result.skills = len(bundle.skills)
        return ids

    def _plan_settings(
        self,
        doc: ExportDoc,
        bundle: ImportBundle,
        agent_ids: dict[str, str],
        flow_ids: dict[str, str],
        result: ImportResult,
    ) -> None:
        roles = {a.id: a.role for a in doc.agents}
        team = {
            role.value: agent_ids[old]
            for role, old in doc.settings.team.items()
            if roles.get(old) == role
        }
        if team:
            bundle.settings[TEAM_SETTING] = team
        flow = flow_ids.get(doc.settings.default_workflow or "")
        if flow:
            bundle.settings[scoped_key(DEFAULT_SETTING)] = flow
        result.settings_replaced = bool(bundle.settings)


def _require_acknowledgement(
    skills: list[SkillRecord], digest: str, acknowledged: str | None
) -> None:
    """The digest covers the whole file, so it is what gets acknowledged."""
    if acknowledged == digest:
        return
    scans = [(s, scan_skill(s.name, s.description, s.body)) for s in skills]
    if not any(scan.needs_acknowledgement for _, scan in scans):
        return
    findings = [
        {**asdict(finding), "skill": skill.name}
        for skill, scan in scans
        for finding in scan.findings
    ]
    raise SkillConfirmationRequired(digest, findings, "This file")


def _plan_agents(doc: ExportDoc, bundle: ImportBundle, skill_ids: dict[str, str]) -> dict[str, str]:
    ids = {agent.id: _new_id() for agent in doc.agents}
    for agent in doc.agents:
        bundle.agents.append(
            AgentRecord(
                **agent.model_dump(exclude={"id", "skills", "requirements", "params"}),
                id=ids[agent.id],
                skills=list(dict.fromkeys(skill_ids[s] for s in agent.skills)),
                requirements=agent.requirements,
                params=agent.params,
                created_at=utcnow(),
            )
        )
    return ids


def _plan_workflows(
    doc: ExportDoc, bundle: ImportBundle, agent_ids: dict[str, str]
) -> dict[str, str]:
    ids = {flow.id: _new_id() for flow in doc.workflows}
    for flow in doc.workflows:
        now = utcnow()
        bundle.workflows.append(
            WorkflowRecord(
                id=ids[flow.id],
                name=flow.name,
                description=flow.description,
                nodes=[
                    node.model_copy(update={"agent_id": agent_ids[node.agent_id]})
                    for node in flow.nodes
                ],
                edges=flow.edges,
                delegation=flow.delegation,
                created_at=now,
                updated_at=now,
            )
        )
    return ids


def _plan_chats(doc: ExportDoc, bundle: ImportBundle) -> None:
    for chat in doc.chats:
        chat_id = _new_id()
        bundle.chats.append(ChatRecord(id=chat_id, **chat.model_dump(exclude={"messages"})))
        bundle.messages += [
            ChatMessageRecord(id=_new_id(), chat_id=chat_id, **message.model_dump())
            for message in chat.messages
        ]


def _plan_runs(
    doc: ExportDoc,
    bundle: ImportBundle,
    agent_ids: dict[str, str],
    flow_ids: dict[str, str],
) -> None:
    ids = {run.id: _new_id() for run in doc.runs}
    flows = {f.name: flow_ids[f.id] for f in doc.workflows}
    for run in doc.runs:
        run_id = ids[run.id]
        # No device, no saved approvals: a follow-up of an imported run asks like a new one.
        bundle.runs.append(
            RunRecord(
                **run.model_dump(
                    exclude={"id", "status", "events", "agents", "parent_run_id", "context_run_ids"}
                ),
                id=run_id,
                status=RunStatus(run.status),
                agents=[
                    a.model_copy(update={"agent_id": agent_ids.get(a.agent_id or "")})
                    for a in run.agents
                ],
                parent_run_id=ids.get(run.parent_run_id or ""),
                context_run_ids=[ids[i] for i in run.context_run_ids if i in ids],
                workflow_id=flows.get(run.workflow_name or ""),
            )
        )
        bundle.events += [
            RunEvent(run_id=run_id, seq=seq, **event.model_dump())
            for seq, event in enumerate(run.events, start=1)
        ]
