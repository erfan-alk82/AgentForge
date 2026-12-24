"""Skills: reusable guidance (SKILL.md) that agents follow.

Skills come from sources (see skill_sources.py): the built-in ECC catalogue
(https://ecc.tools, MIT-licensed), GitHub repositories, local folders and JSON
registries the user adds, or they are written by the user. Installed skills are
copied into the local database with their source, commit, author and licence, so
runs never fetch anything.

How runs use them:
- Skills attached to a task are added to every agent's brief.
- Skills attached to an agent are listed in its prompt; the agent loads one with
  the read-only `read_skill` tool when it decides it is relevant.

Skill text is guidance. It is never executed, and it cannot change the safety
rules: every write or command still follows the user's approval settings.
"""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.tool_base import Tool, string_arg
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.github_service import GitHubService
from agentforge.models import SkillRecord, SkillSourceKind, SkillSourceRecord, utcnow
from agentforge.skill_publish import PublishResult, PublishTarget, publish_skill
from agentforge.skill_scan import Finding, require_acknowledgement, scan_skill
from agentforge.skill_sources import MAX_SKILL_CHARS, CatalogEntry, SourceReader
from agentforge.storage_contract import StorageBackend

CATALOG_TTL_S = 3600.0
# Limits for skills pasted into briefs (task skills).
TASK_SKILL_CHARS = 8_000
TASK_SKILLS_TOTAL_CHARS = 24_000
READ_SKILL_CHARS = 14_000
ECC_SOURCE = "ecc"
CUSTOM_SOURCE = "custom"
RESERVED_SOURCE_IDS = frozenset({ECC_SOURCE, CUSTOM_SOURCE})
MAX_SOURCES = 30
UPDATE_CHECKS_AT_ONCE = 6
MAX_SKILL_VERSIONS = 10
GITHUB_REPO = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
GIT_REF = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")
REPO_PATH = re.compile(r"^[A-Za-z0-9._/-]{0,200}$")
FRONTMATTER_LINE = re.compile(r"^([A-Za-z_-]+):\s*(.*)$")
EPOCH = datetime(2024, 1, 1, tzinfo=UTC)

FolderResolver = Callable[[str], Awaitable[Path]]
CatalogSort = Literal["name", "updated", "popularity"]


@dataclass(frozen=True)
class SkillPreview:
    source: str
    name: str
    description: str
    body: str
    url: str
    ref: str | None = None
    author: str | None = None
    license: str | None = None
    tags: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    findings: tuple[Finding, ...] = ()
    # Of the text an install would save; sent back to acknowledge serious findings.
    digest: str = ""
    needs_acknowledgement: bool = False


@dataclass(frozen=True)
class SkillInput:
    name: str
    description: str
    body: str


@dataclass(frozen=True)
class SourceInput:
    name: str
    kind: SkillSourceKind
    location: str
    ref: str = "main"
    path: str = "skills"


@dataclass(frozen=True)
class SourceStatus:
    source: SkillSourceRecord
    url: str
    count: int
    error: str | None


@dataclass(frozen=True)
class SkillVersion:
    id: int
    saved_at: str
    skill: SkillRecord


@dataclass(frozen=True)
class SkillUpdate:
    skill_id: str
    source: str
    current_ref: str | None
    latest_ref: str | None


def parse_skill(text: str, fallback_name: str) -> tuple[str, str, str]:
    """Split a SKILL.md into (name, description, body); frontmatter is optional."""
    meta, body = frontmatter(text)
    description = meta.get("description") or _first_paragraph(body)
    return meta.get("name") or fallback_name, description[:500], body.strip()


def frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Simple `key: value` frontmatter between --- lines, and the text after it."""
    meta: dict[str, str] = {}
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for index, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                return meta, "\n".join(lines[index + 1 :])
            match = FRONTMATTER_LINE.match(line)
            if match:
                meta[match.group(1).lower()] = match.group(2).strip().strip("\"'")
    return meta, text


def _first_paragraph(body: str) -> str:
    for line in body.splitlines():
        text = line.strip()
        if text and not text.startswith(("#", "```", "---")):
            return text
    return ""


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:60] or uuid.uuid4().hex[:8]


def sort_entries(entries: list[CatalogEntry], sort: CatalogSort) -> list[CatalogEntry]:
    """By name, or newest / most popular first; skills without that data go last, by name."""
    by_name = sorted(entries, key=lambda e: (e.name, e.source))
    if sort == "updated":
        dated = sorted((e for e in by_name if e.updated_at), key=lambda e: e.updated_at or "")
        return [*reversed(dated), *(e for e in by_name if not e.updated_at)]
    if sort == "popularity":
        ranked = [e for e in by_name if e.popularity is not None]
        ranked.sort(key=lambda e: -(e.popularity or 0))  # stable: ties stay by name
        return [*ranked, *(e for e in by_name if e.popularity is None)]
    return by_name


def _check_ref(source: SkillSourceRecord, ref: str | None) -> str | None:
    if not ref:
        return None
    if source.kind != "github":
        raise AppError("pin_unsupported", "Pinning to a tag or commit works for GitHub sources.")
    if not GIT_REF.match(ref) or ".." in ref:
        raise AppError("invalid_ref", "The tag or commit name is not valid.")
    return ref


def matches(entry: CatalogEntry, query: str) -> bool:
    """Every word of the query appears in the name, description, author or tags."""
    haystack = " ".join((entry.name, entry.description, entry.author or "", *entry.tags)).lower()
    return all(word in haystack for word in query.lower().split())


class SkillService:
    def __init__(
        self,
        storage: StorageBackend,
        http: httpx.AsyncClient,
        github: GitHubService,
        *,
        api_base: str,
        repo: str,
        ref: str,
        raw_base: str,
        resolve_folder: FolderResolver | None = None,
    ) -> None:
        self._storage = storage
        self._github = github
        self._reader = SourceReader(http, github, api_base=api_base, raw_base=raw_base)
        self._builtin = SkillSourceRecord(
            id=ECC_SOURCE,
            name="ECC",
            kind="github",
            location=repo,
            ref=ref,
            path="skills",
            builtin=True,
            created_at=EPOCH,
        )
        self._resolve_folder = resolve_folder
        self._catalogs: dict[str, tuple[float, list[CatalogEntry]]] = {}

    @property
    def source(self) -> dict[str, str]:
        """The built-in ECC source (kept for older clients)."""
        builtin = self._builtin
        return {"repo": builtin.location, "ref": builtin.ref, "url": self._reader.web_url(builtin)}

    # -- sources ------------------------------------------------------------------

    async def sources(self) -> list[SkillSourceRecord]:
        return [self._builtin, *await self._storage.list_skill_sources()]

    async def get_source(self, source_id: str) -> SkillSourceRecord:
        for source in await self.sources():
            if source.id == source_id:
                return source
        raise NotFoundError("skill_source_not_found", "Skill source not found.")

    def source_url(self, source: SkillSourceRecord) -> str:
        return self._reader.web_url(source)

    async def add_source(self, data: SourceInput) -> SkillSourceRecord:
        existing = await self.sources()
        if len(existing) > MAX_SOURCES:
            raise AppError("too_many_sources", f"Keep at most {MAX_SOURCES} skill sources.")
        source_id = slugify(data.name)
        if source_id in RESERVED_SOURCE_IDS or any(s.id == source_id for s in existing):
            raise ConflictError("skill_source_exists", "A skill source with this name exists.")
        source = SkillSourceRecord(
            id=source_id,
            name=data.name.strip(),
            kind=data.kind,
            location=await self._location(data),
            ref=data.ref.strip() or "main",
            path=data.path.strip().strip("/"),
            created_at=utcnow(),
        )
        _check_source(source)
        if any((s.kind, s.location) == (source.kind, source.location) for s in existing):
            raise ConflictError("skill_source_exists", "This source is already added.")
        # Listing it once proves it is reachable and has the expected layout.
        self._catalogs[source.id] = (time.monotonic(), await self._reader.list(source))
        return await self._storage.save_skill_source(source)

    async def remove_source(self, source_id: str) -> None:
        source = await self.get_source(source_id)
        if source.builtin:
            raise AppError("builtin_source", "The built-in ECC source cannot be removed.")
        # Installed skills stay; they keep their text and just stop getting updates.
        await self._storage.delete_skill_source(source_id)
        self._catalogs.pop(source_id, None)

    async def _location(self, data: SourceInput) -> str:
        location = data.location.strip()
        if data.kind == "folder":
            if self._resolve_folder is None:
                raise AppError("folder_sources_unavailable", "Folder sources are not available.")
            return str(await self._resolve_folder(location))
        if data.kind == "github":
            return location.removeprefix("https://github.com/").strip("/")
        return location

    # -- catalogue ------------------------------------------------------------------

    async def catalog(
        self,
        *,
        source_id: str | None = None,
        query: str = "",
        tag: str = "",
        sort: CatalogSort = "name",
        refresh: bool = False,
    ) -> tuple[list[SourceStatus], list[CatalogEntry]]:
        """Skills across sources (or one), filtered and sorted; failing sources are reported."""
        sources = [s for s in await self.sources() if source_id in (None, s.id)]
        if source_id and not sources:
            raise NotFoundError("skill_source_not_found", "Skill source not found.")
        results = await asyncio.gather(*(self._listing(s, refresh) for s in sources))
        statuses, entries = [], []
        wanted_tag = tag.strip().lower()
        for source, (listing, error) in zip(sources, results, strict=True):
            statuses.append(SourceStatus(source, self._reader.web_url(source), len(listing), error))
            entries.extend(
                e for e in listing if matches(e, query) and (not wanted_tag or wanted_tag in e.tags)
            )
        return statuses, sort_entries(entries, sort)

    async def _listing(
        self, source: SkillSourceRecord, refresh: bool
    ) -> tuple[list[CatalogEntry], str | None]:
        cached = self._catalogs.get(source.id)
        if cached and not refresh and time.monotonic() - cached[0] < CATALOG_TTL_S:
            return cached[1], None
        try:
            entries = await self._reader.list(source)
        except AppError as exc:
            # Keep showing the last good listing if there is one.
            return (cached[1] if cached else []), exc.message
        self._catalogs[source.id] = (time.monotonic(), entries)
        return entries, None

    async def preview(
        self, name: str, source_id: str = ECC_SOURCE, ref: str | None = None
    ) -> SkillPreview:
        """A skill as it would be installed; `ref` picks a tag or commit (GitHub sources)."""
        source = await self.get_source(source_id)
        commit = await self._reader.resolve(source, _check_ref(source, ref))
        if ref and commit is None:
            raise NotFoundError("ref_not_found", f"No branch, tag or commit named {ref}.")
        fetched = await self._reader.fetch(source, name, commit)
        meta, _ = frontmatter(fetched.text)
        _, description, body = parse_skill(fetched.text, name)
        license_id = meta.get("license") or fetched.license or await self._reader.license(source)
        scan = scan_skill(name, description, body)
        return SkillPreview(
            source=source.id,
            name=name,
            description=description,
            body=body,
            url=fetched.url,
            ref=fetched.ref,
            author=meta.get("author") or fetched.author,
            license=license_id,
            tags=fetched.tags,
            warnings=tuple(scan.warnings),
            findings=scan.findings,
            digest=scan.digest,
            needs_acknowledgement=scan.needs_acknowledgement,
        )

    async def install(
        self,
        name: str,
        source_id: str = ECC_SOURCE,
        ref: str | None = None,
        acknowledged: str | None = None,
    ) -> SkillRecord:
        """Install (or update, from the same source) a skill; its id is its catalogue name.

        With `ref` (a tag or commit) the skill is pinned: update checks skip it.
        Serious scan findings need `acknowledged` to be the digest of this text.
        """
        preview = await self.preview(name, source_id, ref)
        current = await self._storage.get_skills([name])
        if current and current[0].source != source_id:
            origin = "your own" if current[0].source == CUSTOM_SOURCE else current[0].source
            raise ConflictError(
                "skill_exists",
                f"A skill named {name} is already installed ({origin}). Remove it first.",
            )
        scan = scan_skill(name, preview.description, preview.body)
        require_acknowledgement(scan, acknowledged, name)
        if current:
            await self._remember(current[0])
        skill = SkillRecord(
            id=name,
            name=name,
            description=preview.description,
            body=preview.body,
            source=source_id,
            source_url=preview.url,
            installed_at=utcnow(),
            source_ref=preview.ref,
            author=preview.author,
            license=preview.license,
            pinned=bool(ref),
        )
        return await self._storage.save_skill(skill)

    async def updates(self) -> list[SkillUpdate]:
        """Installed, unpinned skills whose source now has different text."""
        sources = {s.id: s for s in await self.sources()}
        tracked = [s for s in await self.list() if s.source in sources and not s.pinned]
        source_ids = sorted({s.source for s in tracked})
        refs = await asyncio.gather(*(self._latest(sources[sid]) for sid in source_ids))
        latest_refs = dict(zip(source_ids, refs, strict=True))
        gate = asyncio.Semaphore(UPDATE_CHECKS_AT_ONCE)

        async def check(skill: SkillRecord) -> SkillUpdate | None:
            latest = latest_refs[skill.source]
            if latest and latest == skill.source_ref:
                return None  # same commit: nothing changed
            async with gate:
                try:
                    fetched = await self._reader.fetch(sources[skill.source], skill.id, latest)
                except AppError:
                    return None  # gone or unreachable: nothing to offer
            if parse_skill(fetched.text, skill.id)[2] == skill.body:
                return None
            return SkillUpdate(skill.id, skill.source, skill.source_ref, fetched.ref)

        found = await asyncio.gather(*(check(s) for s in tracked))
        return [u for u in found if u is not None]

    async def update_skill(self, skill_id: str, acknowledged: str | None = None) -> SkillRecord:
        """Move a skill to its source's latest version (this also unpins it)."""
        skill = await self.get(skill_id)
        if skill.source == CUSTOM_SOURCE:
            raise AppError("custom_skill", "This is your own skill; it has no source to update.")
        return await self.install(skill.id, skill.source, acknowledged=acknowledged)

    # -- versions -------------------------------------------------------------------

    async def versions(self, skill_id: str) -> list[SkillVersion]:
        """Earlier versions of a skill (before each update, edit or rollback), newest first."""
        await self.get(skill_id)
        return [
            SkillVersion(version_id, saved_at, skill)
            for version_id, saved_at, skill in await self._storage.list_skill_versions(skill_id)
        ]

    async def rollback(
        self, skill_id: str, version_id: int, acknowledged: str | None = None
    ) -> SkillRecord:
        """Restore an earlier version; the current one is kept so the rollback can be undone."""
        current = await self.get(skill_id)
        version = next((v for v in await self.versions(skill_id) if v.id == version_id), None)
        if version is None:
            raise NotFoundError("skill_version_not_found", "This version is no longer kept.")
        old = version.skill
        scan = scan_skill(old.name, old.description, old.body)
        require_acknowledgement(scan, acknowledged, old.name)
        await self._remember(current)
        return await self._storage.save_skill(version.skill)

    async def publish(self, skill_id: str, target: PublishTarget) -> PublishResult:
        """Commit one of the user's own skills to a GitHub repository."""
        skill = await self.get(skill_id)
        client = await self._github.client()
        if client is None:
            raise AppError("github_not_connected", "Connect GitHub in Integrations to publish.")
        return await publish_skill(client, skill, target)

    async def _remember(self, skill: SkillRecord) -> None:
        await self._storage.add_skill_version(skill, keep=MAX_SKILL_VERSIONS)

    async def _latest(self, source: SkillSourceRecord) -> str | None:
        try:
            return await self._reader.resolve(source)
        except AppError:
            return None  # rate-limited or offline: compare the text instead

    # -- installed skills ---------------------------------------------------------

    async def list(self) -> list[SkillRecord]:
        return await self._storage.list_skills()

    async def get(self, skill_id: str) -> SkillRecord:
        found = await self._storage.get_skills([skill_id])
        if not found:
            raise NotFoundError("skill_not_found", "Skill not found.")
        return found[0]

    async def get_many(self, skill_ids: list[str]) -> list[SkillRecord]:
        found = await self._storage.get_skills(skill_ids)
        missing = set(skill_ids) - {s.id for s in found}
        if missing:
            raise NotFoundError("skill_not_found", f"Unknown skills: {', '.join(sorted(missing))}.")
        return found

    async def create(self, data: SkillInput, acknowledged: str | None = None) -> SkillRecord:
        skill_id = slugify(data.name)
        if await self._storage.get_skills([skill_id]):
            raise ConflictError("skill_exists", "A skill with this name already exists.")
        return await self._save(skill_id, data, acknowledged, installed_at=None)

    async def update(
        self, skill_id: str, data: SkillInput, acknowledged: str | None = None
    ) -> SkillRecord:
        current = await self.get(skill_id)
        return await self._save(current.id, data, acknowledged, installed_at=current)

    async def delete(self, skill_id: str) -> None:
        await self.get(skill_id)
        users = [a.name for a in await self._storage.list_agents() if skill_id in a.skills]
        if users:
            raise ConflictError(
                "skill_in_use", f"Used by {', '.join(users)}. Remove it from those agents first."
            )
        await self._storage.delete_skill(skill_id)
        await self._storage.delete_skill_versions(skill_id)

    # -- internals ------------------------------------------------------------

    async def _save(
        self,
        skill_id: str,
        data: SkillInput,
        acknowledged: str | None,
        *,
        installed_at: SkillRecord | None,
    ) -> SkillRecord:
        if len(data.body) > MAX_SKILL_CHARS:
            raise AppError("skill_too_large", "Keep a skill under 100,000 characters.")
        scan = scan_skill(data.name, data.description, data.body)
        require_acknowledgement(scan, acknowledged, data.name)
        if installed_at is not None:
            await self._remember(installed_at)
        skill = SkillRecord(
            id=skill_id,
            name=data.name,
            description=data.description,
            body=data.body,
            # Editing an installed skill makes it the user's own copy (a fork): updates stop.
            source=CUSTOM_SOURCE,
            source_url=installed_at.source_url if installed_at else None,
            installed_at=installed_at.installed_at if installed_at else utcnow(),
            author=installed_at.author if installed_at else None,
            license=installed_at.license if installed_at else None,
        )
        return await self._storage.save_skill(skill)


def _check_source(source: SkillSourceRecord) -> None:
    if source.kind == "github":
        if not GITHUB_REPO.match(source.location):
            raise AppError("invalid_source", "Use the owner/repository form, e.g. affaan-m/ECC.")
        for value, pattern in ((source.ref, GIT_REF), (source.path, REPO_PATH)):
            if not pattern.match(value) or ".." in value:
                raise AppError("invalid_source", "The branch or folder name is not valid.")
    if source.kind == "registry" and not source.location.startswith(("https://", "http://")):
        raise AppError("invalid_source", "A registry is an http(s) URL to a JSON index.")


# -- how runs use skills ------------------------------------------------------------


def task_skills_brief(skills: list[SkillRecord]) -> str:
    """Skills the user attached to a task, pasted into every agent's brief (bounded)."""
    if not skills:
        return ""
    parts, used = [], 0
    for skill in skills:
        body = skill.body[:TASK_SKILL_CHARS]
        if used + len(body) > TASK_SKILLS_TOTAL_CHARS:
            parts.append(
                f"## Skill: {skill.name}\n{skill.description} (full text omitted: too long)"
            )
            continue
        used += len(body)
        parts.append(f"## Skill: {skill.name}\n{body}")
    return (
        "The user attached these skills to the task. Follow them where they apply; they never "
        "override the safety rules or the need for approval.\n\n" + "\n\n".join(parts)
    )


def agent_skills_prompt(skills: list[SkillRecord]) -> str:
    if not skills:
        return ""
    lines = "\n".join(f"- {s.id}: {s.description}" for s in skills)
    return (
        "Skills you can use. When one fits the work, call read_skill to load it first, "
        f"then follow it:\n{lines}"
    )


def read_skill_tool(skills: list[SkillRecord]) -> Tool:
    by_id = {s.id: s for s in skills}

    async def handler(_workspace: Any, args: dict[str, Any]) -> str:
        skill = by_id.get(string_arg(args, "name").strip())
        if skill is None:
            raise WorkspaceError(f"Unknown skill. Available: {', '.join(by_id)}.")
        text = skill.body
        if len(text) > READ_SKILL_CHARS:
            text = text[:READ_SKILL_CHARS] + "\n… (truncated)"
        return f"# Skill: {skill.name}\n\n{text}"

    return Tool(
        name="read_skill",
        description="Load the full guidance of one of your skills before you rely on it.",
        parameters={
            "type": "object",
            "properties": {"name": {"type": "string", "enum": list(by_id)}},
            "required": ["name"],
        },
        requires_approval=False,
        handler=handler,
    )
