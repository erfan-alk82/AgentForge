"""Where skills come from: GitHub repositories, local folders and JSON registries.

Each source can list its skills and fetch one SKILL.md. Fetching only reads
text; skill content is never executed. Three kinds:

- github: a repository with <path>/<name>/SKILL.md (ECC is the built-in one).
  Installs are pinned to the commit the ref pointed at, for update checks.
- folder: a local folder with <name>/SKILL.md (or skills/<name>/SKILL.md).
- registry: a URL to a JSON index:
  {"skills": [{"name", "url", "description"?, "author"?, "license"?,
               "tags"?: [...], "version"?, "updated"?: ISO date,
               "popularity"?: integer (stars, installs; the registry decides)}]}
  where "url" points at the raw SKILL.md.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from agentforge.agent.permissions import RISKY_COMMAND
from agentforge.errors import AppError, NotFoundError
from agentforge.github_service import API_VERSION, GitHubService
from agentforge.models import SkillSourceRecord

SKILL_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")
COMMIT_SHA = re.compile(r"^[0-9a-f]{40}$")
MAX_SKILL_CHARS = 100_000
MAX_RESPONSE_BYTES = 2_000_000
MAX_INDEX_SKILLS = 2_000
MAX_TAGS = 10
REQUEST_TIMEOUT_S = 20.0
SHELL_BLOCK = re.compile(r"```\s*(bash|sh|shell|zsh|console|powershell|pwsh|ps1|cmd|bat)\b", re.I)
NETWORK_FETCH = re.compile(r"\b(curl|wget|Invoke-WebRequest|iwr)\b", re.I)


@dataclass(frozen=True)
class CatalogEntry:
    source: str
    name: str
    url: str
    description: str = ""
    author: str | None = None
    license: str | None = None
    tags: tuple[str, ...] = ()
    # Only registries report these; other sources leave them empty.
    updated_at: str | None = None
    popularity: int | None = None


@dataclass(frozen=True)
class FetchedSkill:
    text: str
    url: str
    # Commit (GitHub) or version (registry) the text came from, if known.
    ref: str | None = None
    author: str | None = None
    license: str | None = None
    tags: tuple[str, ...] = ()


def skill_warnings(body: str) -> list[str]:
    """Plain-language notes on what a skill asks agents to do (it is never executed)."""
    warnings = []
    if SHELL_BLOCK.search(body):
        warnings.append(
            "Contains shell commands. Agents may propose running them; "
            "each command still follows your approval settings."
        )
    if RISKY_COMMAND.search(body):
        warnings.append(
            "Mentions risky commands (such as rm -rf, force-push, sudo or piping a download "
            "into a shell). These always ask for approval."
        )
    if NETWORK_FETCH.search(body):
        warnings.append("Asks agents to download from the internet (curl, wget, …).")
    return warnings


class SourceReader:
    def __init__(
        self, http: httpx.AsyncClient, github: GitHubService, *, api_base: str, raw_base: str
    ) -> None:
        self._http = http
        self._github = github
        self._api_base = api_base.rstrip("/")
        self._raw_base = raw_base.rstrip("/")

    def web_url(self, source: SkillSourceRecord) -> str:
        if source.kind == "github":
            return f"https://github.com/{source.location}"
        return source.location

    async def list(self, source: SkillSourceRecord) -> list[CatalogEntry]:
        if source.kind == "github":
            return await self._github_list(source)
        if source.kind == "folder":
            return await asyncio.to_thread(_folder_list, source)
        return await self._registry_list(source)

    async def resolve(self, source: SkillSourceRecord, ref: str | None = None) -> str | None:
        """The commit a GitHub ref (the source's, or a tag/commit) points at now."""
        if source.kind != "github":
            return None
        url = f"{self._api_base}/repos/{source.location}/commits/{ref or source.ref}"
        try:
            data = await self._get(url, api=True)
        except NotFoundError:
            return None
        sha = data.get("sha") if isinstance(data, dict) else None
        return sha if isinstance(sha, str) and COMMIT_SHA.match(sha) else None

    async def fetch(
        self, source: SkillSourceRecord, name: str, ref: str | None = None
    ) -> FetchedSkill:
        if not SKILL_NAME.match(name):
            raise AppError("invalid_skill", "Skill names use lowercase letters, digits and dashes.")
        if source.kind == "github":
            fetched = await self._github_fetch(source, name, ref)
        elif source.kind == "folder":
            fetched = await asyncio.to_thread(_folder_fetch, source, name)
        else:
            fetched = await self._registry_fetch(source, name)
        if not fetched.text.strip():
            raise NotFoundError("skill_not_found", f"The skill {name} is empty.")
        if len(fetched.text) > MAX_SKILL_CHARS:
            raise AppError("skill_too_large", "This skill is too large to install.")
        return fetched

    async def license(self, source: SkillSourceRecord) -> str | None:
        if source.kind != "github":
            return None
        try:
            data = await self._get(f"{self._api_base}/repos/{source.location}/license", api=True)
        except AppError:
            return None  # the licence is informational; never block on it
        info = data.get("license") if isinstance(data, dict) else None
        spdx = info.get("spdx_id") if isinstance(info, dict) else None
        return spdx if isinstance(spdx, str) and spdx != "NOASSERTION" else None

    # -- GitHub -------------------------------------------------------------------

    async def _github_list(self, source: SkillSourceRecord) -> list[CatalogEntry]:
        url = f"{self._api_base}/repos/{source.location}/contents/{source.path}"
        data = await self._get(url, params={"ref": source.ref}, api=True)
        if not isinstance(data, list):
            raise AppError("catalog_unavailable", "The skill source had an unexpected format.")
        owner = source.location.split("/", 1)[0]
        return [
            CatalogEntry(source.id, item["name"], self._github_url(source, item["name"]), "", owner)
            for item in data
            if isinstance(item, dict)
            and item.get("type") == "dir"
            and SKILL_NAME.match(str(item.get("name", "")))
        ]

    async def _github_fetch(
        self, source: SkillSourceRecord, name: str, ref: str | None
    ) -> FetchedSkill:
        at = ref or source.ref
        url = f"{self._raw_base}/{source.location}/{at}/{source.path}/{name}/SKILL.md"
        text = await self._get(url)
        owner = source.location.split("/", 1)[0]
        return FetchedSkill(str(text), self._github_url(source, name, at), ref, author=owner)

    def _github_url(self, source: SkillSourceRecord, name: str, ref: str | None = None) -> str:
        return f"https://github.com/{source.location}/tree/{ref or source.ref}/{source.path}/{name}"

    # -- registry -------------------------------------------------------------------

    async def _registry_index(self, source: SkillSourceRecord) -> list[dict[str, Any]]:
        data = await self._get(source.location, as_json=True)
        items = data.get("skills") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise AppError("catalog_unavailable", 'A registry index needs a "skills" list.')
        return [
            item
            for item in items[:MAX_INDEX_SKILLS]
            if isinstance(item, dict)
            and SKILL_NAME.match(str(item.get("name", "")))
            and _is_http(item.get("url"))
        ]

    async def _registry_list(self, source: SkillSourceRecord) -> list[CatalogEntry]:
        return [
            CatalogEntry(
                source.id,
                item["name"],
                item["url"],
                _text(item.get("description"), 500),
                _text(item.get("author"), 100) or None,
                _text(item.get("license"), 60) or None,
                _tags(item.get("tags")),
                _text(item.get("updated"), 40) or None,
                _count(item.get("popularity")),
            )
            for item in await self._registry_index(source)
        ]

    async def _registry_fetch(self, source: SkillSourceRecord, name: str) -> FetchedSkill:
        item = next((i for i in await self._registry_index(source) if i["name"] == name), None)
        if item is None:
            raise NotFoundError("skill_not_found", f"This source has no skill named {name}.")
        text = await self._get(item["url"])
        return FetchedSkill(
            str(text),
            item["url"],
            _text(item.get("version"), 60) or None,
            _text(item.get("author"), 100) or None,
            _text(item.get("license"), 60) or None,
            _tags(item.get("tags")),
        )

    # -- HTTP ---------------------------------------------------------------------

    async def _get(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        api: bool = False,
        as_json: bool = False,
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
                f"Could not reach the skill source ({type(exc).__name__}). Check your connection.",
            ) from exc
        if response.status_code == 404:
            raise NotFoundError("skill_not_found", "Not found in the skill source.")
        if response.status_code in (403, 429):
            raise AppError(
                "catalog_rate_limited",
                "The skill source refused the request or its rate limit was reached. Try again "
                "later; for GitHub, connecting it in Integrations raises the limit.",
            )
        if response.status_code >= 400:
            raise AppError(
                "catalog_unavailable", f"The skill source answered {response.status_code}."
            )
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise AppError("catalog_unavailable", "The skill source sent too much data.")
        if not (api or as_json):
            return response.text
        try:
            return response.json()
        except ValueError as exc:
            raise AppError("catalog_unavailable", "The skill source did not send JSON.") from exc


# -- local folders -------------------------------------------------------------------


def _folder_root(source: SkillSourceRecord) -> Path:
    root = Path(source.location)
    nested = root / "skills"
    return nested if nested.is_dir() else root


def _folder_list(source: SkillSourceRecord) -> list[CatalogEntry]:
    root = _folder_root(source)
    if not root.is_dir():
        raise AppError("catalog_unavailable", f"The folder {source.location} no longer exists.")
    return [
        CatalogEntry(source.id, child.name, str(child / "SKILL.md"))
        for child in sorted(root.iterdir())
        if SKILL_NAME.match(child.name) and (child / "SKILL.md").is_file()
    ][:MAX_INDEX_SKILLS]


def _folder_fetch(source: SkillSourceRecord, name: str) -> FetchedSkill:
    root = _folder_root(source).resolve()
    path = (root / name / "SKILL.md").resolve()
    # A symlink must not lead outside the source folder.
    if not path.is_relative_to(root) or not path.is_file():
        raise NotFoundError("skill_not_found", f"This folder has no skill named {name}.")
    if path.stat().st_size > MAX_RESPONSE_BYTES:
        raise AppError("skill_too_large", "This skill is too large to install.")
    return FetchedSkill(path.read_text(encoding="utf-8", errors="replace"), str(path))


# -- helpers ----------------------------------------------------------------------------


def _is_http(value: object) -> bool:
    return isinstance(value, str) and value.startswith(("https://", "http://"))


def _text(value: object, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _count(value: object) -> int | None:
    # bool is an int in Python; a registry flag must not read as a count.
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def _tags(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    tags = (t.strip().lower()[:30] for t in value if isinstance(t, str) and t.strip())
    return tuple(tags)[:MAX_TAGS]
