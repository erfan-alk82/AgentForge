"""Publish the user's own skills to a GitHub repository (as <path>/<name>/SKILL.md).

Publishing uses the GitHub integration's token through the contents API: one
commit per skill, creating or updating the file. Only skills the user wrote or
edited (source "custom") can be published; an unmodified installed skill is
someone else's work. Edited copies keep the original author and licence in the
frontmatter.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass

from agentforge.errors import AppError
from agentforge.github_service import GitHubClient, GitHubError, check_repo
from agentforge.models import SkillRecord

GIT_BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")
REPO_FOLDER = re.compile(r"^[A-Za-z0-9._/-]{0,200}$")
MAX_MESSAGE_CHARS = 200
LINE_BREAKS = re.compile(r"[\r\n]+")


@dataclass(frozen=True)
class PublishTarget:
    repo: str
    branch: str = "main"
    path: str = "skills"
    message: str = ""


@dataclass(frozen=True)
class PublishResult:
    url: str
    commit: str | None
    created: bool


def skill_markdown(skill: SkillRecord) -> str:
    """The SKILL.md text: simple frontmatter, then the body."""
    meta = {
        "name": skill.id,
        "description": skill.description,
        "author": skill.author,
        "license": skill.license,
    }
    lines = [f"{key}: {LINE_BREAKS.sub(' ', text).strip()}" for key, text in meta.items() if text]
    return "---\n" + "\n".join(lines) + "\n---\n\n" + skill.body.strip() + "\n"


def check_target(target: PublishTarget) -> PublishTarget:
    try:
        repo = check_repo(target.repo.strip().removeprefix("https://github.com/").strip("/"))
    except GitHubError as exc:
        raise AppError("invalid_target", str(exc)) from exc
    branch = target.branch.strip() or "main"
    path = target.path.strip().strip("/")
    for value, pattern in ((branch, GIT_BRANCH), (path, REPO_FOLDER)):
        if not pattern.match(value) or ".." in value:
            raise AppError("invalid_target", "The branch or folder name is not valid.")
    return PublishTarget(repo, branch, path, target.message.strip()[:MAX_MESSAGE_CHARS])


async def publish_skill(
    client: GitHubClient, skill: SkillRecord, target: PublishTarget
) -> PublishResult:
    if skill.source != "custom":
        raise AppError(
            "not_your_skill",
            "Only your own skills can be published. Edit an installed skill to make it yours.",
        )
    target = check_target(target)
    file_path = "/".join(p for p in (target.path, skill.id, "SKILL.md") if p)
    api_path = f"/repos/{target.repo}/contents/{file_path}"
    existing_sha = await _existing_sha(client, api_path, target.branch)
    body = {
        "message": target.message or f"Publish skill {skill.id}",
        "content": base64.b64encode(skill_markdown(skill).encode()).decode(),
        "branch": target.branch,
    }
    if existing_sha:
        body["sha"] = existing_sha
    try:
        data = await client.request("PUT", api_path, json=body)
    except GitHubError as exc:
        raise AppError("publish_failed", f"Could not publish: {exc}") from exc
    content = data.get("content") if isinstance(data, dict) else None
    commit = data.get("commit") if isinstance(data, dict) else None
    url = content.get("html_url") if isinstance(content, dict) else None
    return PublishResult(
        url=url or f"https://github.com/{target.repo}/blob/{target.branch}/{file_path}",
        commit=commit.get("sha") if isinstance(commit, dict) else None,
        created=existing_sha is None,
    )


async def _existing_sha(client: GitHubClient, api_path: str, branch: str) -> str | None:
    try:
        data = await client.request("GET", api_path, params={"ref": branch})
    except GitHubError as exc:
        if exc.status == 404:
            return None  # a new file
        raise AppError("publish_failed", f"Could not publish: {exc}") from exc
    sha = data.get("sha") if isinstance(data, dict) else None
    if not isinstance(sha, str):
        raise AppError("publish_failed", "The target path is a folder, not a SKILL.md file.")
    return sha
