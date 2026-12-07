"""Skills: reusable guidance (SKILL.md) that agents follow.

Skills come from the ECC catalogue (https://ecc.tools, MIT-licensed, hosted on
GitHub as skills/<name>/SKILL.md) or are written by the user. Installed skills
are copied into the local database, so runs never fetch anything.

How runs use them:
- Skills attached to a task are added to every agent's brief.
- Skills attached to an agent are listed in its prompt; the agent loads one with
  the read-only `read_skill` tool when it decides it is relevant.

Skill text is guidance. It is never executed, and it cannot change the safety
rules: every write or command still needs the user's approval.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.tool_base import Tool, string_arg
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.github_service import API_VERSION, GitHubService
from agentforge.models import SkillRecord, utcnow
from agentforge.storage import Storage

SKILL_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")
MAX_SKILL_CHARS = 100_000
CATALOG_TTL_S = 3600.0
REQUEST_TIMEOUT_S = 20.0
# Limits for skills pasted into briefs (task skills).
TASK_SKILL_CHARS = 8_000
TASK_SKILLS_TOTAL_CHARS = 24_000
READ_SKILL_CHARS = 14_000
ECC_SOURCE = "ecc"
CUSTOM_SOURCE = "custom"


@dataclass(frozen=True)
class CatalogEntry:
    name: str
    url: str


@dataclass(frozen=True)
class SkillPreview:
    name: str
    description: str
    body: str
    url: str


@dataclass(frozen=True)
class SkillInput:
    name: str
    description: str
    body: str


def parse_skill(text: str, fallback_name: str) -> tuple[str, str, str]:
    """Split a SKILL.md into (name, description, body); frontmatter is optional."""
    meta: dict[str, str] = {}
    body = text
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for index, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                body = "\n".join(lines[index + 1 :])
                break
            match = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
            if match:
                meta[match.group(1).lower()] = match.group(2).strip().strip("\"'")
    description = meta.get("description") or _first_paragraph(body)
    return meta.get("name") or fallback_name, description[:500], body.strip()


def _first_paragraph(body: str) -> str:
    for line in body.splitlines():
        text = line.strip()
        if text and not text.startswith(("#", "```", "---")):
            return text
    return ""


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:60] or uuid.uuid4().hex[:8]


class SkillService:
    def __init__(
        self,
        storage: Storage,
        http: httpx.AsyncClient,
        github: GitHubService,
        *,
        api_base: str,
        repo: str,
        ref: str,
        raw_base: str,
    ) -> None:
        self._storage = storage
        self._http = http
        self._github = github
        self._api_base = api_base.rstrip("/")
        self._repo = repo
        self._ref = ref
        self._raw_base = raw_base.rstrip("/")
        self._catalog: tuple[float, list[CatalogEntry]] | None = None

    @property
    def source(self) -> dict[str, str]:
        return {"repo": self._repo, "ref": self._ref, "url": f"https://github.com/{self._repo}"}

    # -- catalogue ------------------------------------------------------------

    async def catalog(self, *, refresh: bool = False) -> list[CatalogEntry]:
        cached = self._catalog
        if cached and not refresh and time.monotonic() - cached[0] < CATALOG_TTL_S:
            return cached[1]
        url = f"{self._api_base}/repos/{self._repo}/contents/skills"
        data = await self._get(url, params={"ref": self._ref}, api=True)
        if not isinstance(data, list):
            raise AppError("catalog_unavailable", "The skill catalogue had an unexpected format.")
        entries = [
            CatalogEntry(item["name"], self._web_url(item["name"]))
            for item in data
            if isinstance(item, dict)
            and item.get("type") == "dir"
            and SKILL_NAME.match(str(item.get("name", "")))
        ]
        self._catalog = (time.monotonic(), entries)
        return entries

    async def preview(self, name: str) -> SkillPreview:
        if not SKILL_NAME.match(name):
            raise AppError("invalid_skill", "Skill names use lowercase letters, digits and dashes.")
        url = f"{self._raw_base}/{self._repo}/{self._ref}/skills/{name}/SKILL.md"
        text = await self._get(url)
        if not isinstance(text, str) or not text.strip():
            raise NotFoundError("skill_not_found", f"The catalogue has no skill named {name}.")
        if len(text) > MAX_SKILL_CHARS:
            raise AppError("skill_too_large", "This skill is too large to install.")
        _, description, body = parse_skill(text, name)
        return SkillPreview(name, description, body, self._web_url(name))

    async def install(self, name: str) -> SkillRecord:
        preview = await self.preview(name)
        skill = SkillRecord(
            id=preview.name,
            name=preview.name,
            description=preview.description,
            body=preview.body,
            source=ECC_SOURCE,
            source_url=preview.url,
            installed_at=utcnow(),
        )
        return await self._storage.save_skill(skill)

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

    async def create(self, data: SkillInput) -> SkillRecord:
        skill_id = slugify(data.name)
        if await self._storage.get_skills([skill_id]):
            raise ConflictError("skill_exists", "A skill with this name already exists.")
        return await self._save(skill_id, data, installed_at=None)

    async def update(self, skill_id: str, data: SkillInput) -> SkillRecord:
        current = await self.get(skill_id)
        return await self._save(current.id, data, installed_at=current)

    async def delete(self, skill_id: str) -> None:
        await self.get(skill_id)
        users = [a.name for a in await self._storage.list_agents() if skill_id in a.skills]
        if users:
            raise ConflictError(
                "skill_in_use", f"Used by {', '.join(users)}. Remove it from those agents first."
            )
        await self._storage.delete_skill(skill_id)

    # -- internals ------------------------------------------------------------

    async def _save(
        self, skill_id: str, data: SkillInput, *, installed_at: SkillRecord | None
    ) -> SkillRecord:
        if len(data.body) > MAX_SKILL_CHARS:
            raise AppError("skill_too_large", "Keep a skill under 100,000 characters.")
        skill = SkillRecord(
            id=skill_id,
            name=data.name,
            description=data.description,
            body=data.body,
            # Editing a catalogue skill makes it the user's own copy.
            source=CUSTOM_SOURCE,
            source_url=installed_at.source_url if installed_at else None,
            installed_at=installed_at.installed_at if installed_at else utcnow(),
        )
        return await self._storage.save_skill(skill)

    def _web_url(self, name: str) -> str:
        return f"https://github.com/{self._repo}/tree/{self._ref}/skills/{name}"

    async def _get(
        self, url: str, *, params: dict[str, str] | None = None, api: bool = False
    ) -> Any:
        headers: dict[str, str] = {}
        if api:
            headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": API_VERSION}
            client = await self._github.client()
            if client is not None:
                # A connected account gets GitHub's higher rate limit.
                headers["Authorization"] = f"Bearer {client.token}"
        try:
            response = await self._http.get(
                url, params=params, headers=headers, timeout=REQUEST_TIMEOUT_S
            )
        except httpx.HTTPError as exc:
            raise AppError(
                "catalog_unreachable",
                f"Could not reach the skill catalogue ({type(exc).__name__}). "
                "Check your connection.",
            ) from exc
        if response.status_code == 404:
            raise NotFoundError("skill_not_found", "Not found in the skill catalogue.")
        if response.status_code in (403, 429):
            raise AppError(
                "catalog_rate_limited",
                "GitHub's rate limit was reached. "
                "Try again later, or connect GitHub in Integrations for a higher limit.",
            )
        if response.status_code >= 400:
            raise AppError("catalog_unavailable", f"The catalogue answered {response.status_code}.")
        return response.json() if api else response.text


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
