"""Skills that fit a workspace's stack, offered and never installed on their own (#95).

Matching happens here, against the listings of the sources the user configured; nothing
about the workspace is sent anywhere. Installing a suggestion is the ordinary
marketplace install, with its preview and security scan.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

from agentforge.skill_sources import CatalogEntry
from agentforge.skills_service import SkillService
from agentforge.stack_detection import TECHNOLOGIES, Technology, detect_stack
from agentforge.storage_contract import StorageBackend

DISMISSED_SETTING = "skill_suggestions_dismissed"
MAX_SUGGESTIONS = 8
MAX_PER_TECHNOLOGY = 3
MAX_DISMISSED = 500


@dataclass(frozen=True)
class Suggestion:
    source: str
    name: str
    description: str
    reason: str


def _words(text: str) -> str:
    """Lowercase words joined and wrapped by dashes, so only whole words match."""
    return f"-{'-'.join(re.findall(r'[a-z0-9]+', text.lower()))}-"


def match_skills(
    stack: list[Technology], entries: list[CatalogEntry], excluded: set[tuple[str, str]]
) -> list[Suggestion]:
    """Entries whose name or tags name a detected technology. `excluded` is (source, name)."""
    chosen: dict[str, Suggestion] = {}
    for technology in stack:
        terms = [_words(term) for term in TECHNOLOGIES[technology.name]]
        added = 0
        for entry in entries:
            if added == MAX_PER_TECHNOLOGY or len(chosen) == MAX_SUGGESTIONS:
                break
            if entry.name in chosen or (entry.source, entry.name) in excluded:
                continue
            labels = [_words(label) for label in (entry.name, *entry.tags)]
            if any(term in label for term in terms for label in labels):
                chosen[entry.name] = Suggestion(
                    entry.source, entry.name, entry.description, technology.evidence
                )
                added += 1
    return list(chosen.values())


def _key(workspace_id: str) -> str:
    return f"{DISMISSED_SETTING}:{workspace_id}"


async def _dismissed(storage: StorageBackend, workspace_id: str) -> list[list[str]]:
    stored = await storage.get_setting(_key(workspace_id))
    return stored if isinstance(stored, list) else []


async def suggest_skills(
    storage: StorageBackend, skills: SkillService, workspace_id: str, root: Path
) -> list[Suggestion]:
    stack = await asyncio.to_thread(detect_stack, root)
    if not stack:
        return []  # nothing to match, so don't even list the sources
    # A source that can't be reached is left out; the others still answer.
    _, entries = await skills.catalog()
    installed = {skill.id for skill in await skills.list()}
    excluded = {(source, name) for source, name in await _dismissed(storage, workspace_id)}
    # A name can be installed from one source only, so hide it from every source.
    excluded |= {(e.source, e.name) for e in entries if e.name in installed}
    return match_skills(stack, entries, excluded)


async def dismiss_suggestion(
    storage: StorageBackend, workspace_id: str, source: str, name: str
) -> None:
    """Don't suggest this skill for this workspace again."""
    dismissed = await _dismissed(storage, workspace_id)
    if [source, name] not in dismissed:
        kept = [*dismissed, [source, name]][-MAX_DISMISSED:]
        await storage.set_setting(_key(workspace_id), kept)
