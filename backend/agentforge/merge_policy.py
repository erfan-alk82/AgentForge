"""Whether a published change may be merged without a person (#91, ADR 0046).

`decide` is pure and answers "no" whenever something can't be established. The merge itself is
in `ci_fix.py`, which only asks about commits AgentForge published and whose checks passed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase
from typing import Any

# A change larger than this is not "low-risk".
MAX_FILES = 10
MAX_CHANGED_LINES = 200

# Never merged automatically, whatever the project adds: what runs code, decides what is
# installed, or guards access. Matched against the whole path and each part, in lower case.
ALWAYS_PROTECTED = (
    ".github",
    ".git*",
    ".husky",
    ".vscode",
    ".claude",
    "claude.md",
    "agents.md",
    ".env*",
    "*.pem",
    "*.key",
    "dockerfile*",
    "docker-compose*",
    "*.lock",
    "*lock.json",
    "*lock.yaml",
    "package.json",
    "pyproject.toml",
    "cargo.toml",
    "requirements*.txt",
    "makefile",
    "*.sh",
    "*.ps1",
    "*migration*",
    "*schema*",
    "*auth*",
    "*secret*",
    "*permission*",
    "*polic*",
)


def is_protected(path: str, patterns: Iterable[str]) -> bool:
    """Whether a repository path, or a folder above it, matches a protected pattern."""
    path = path.lower().strip("/")
    parts = path.split("/")
    candidates = [*parts, *("/".join(parts[:end]) for end in range(2, len(parts) + 1))]
    return any(
        fnmatchcase(candidate, pattern.lower().strip().strip("/"))
        for pattern in patterns
        if pattern.strip()
        for candidate in candidates
    )


def decide(
    policy: str,
    protected: Sequence[str],
    pull: dict[str, Any],
    files: Sequence[dict[str, Any]],
) -> list[str]:
    """Why the pull request waits for a person. An empty list means it may be merged.

    `pull` and `files` are GitHub's pull request and its changed files.
    """
    if policy != "low_risk":
        return ["The project merges only by hand."]
    reasons: list[str] = []
    if pull.get("draft"):
        reasons.append("It is a draft.")
    if pull.get("mergeable") is not True:
        reasons.append("GitHub does not say it can be merged without conflicts.")
    count = pull.get("changed_files")
    if not isinstance(count, int) or count > MAX_FILES or count != len(files):
        reasons.append(f"It changes more than {MAX_FILES} files, or not all of them were read.")
    added, removed = pull.get("additions"), pull.get("deletions")
    if not isinstance(added, int) or not isinstance(removed, int):
        reasons.append("Its size is unknown.")
    elif added + removed > MAX_CHANGED_LINES:
        reasons.append(f"It changes more than {MAX_CHANGED_LINES} lines.")
    patterns = (*ALWAYS_PROTECTED, *protected)
    for item in files:
        name = str(item.get("filename", ""))
        names = [name, str(item.get("previous_filename") or "")]
        if any(n and is_protected(n, patterns) for n in names):
            reasons.append(f"Protected path: {name}")
        elif item.get("status") in ("removed", "renamed"):
            reasons.append(f"It removes or renames {name}.")
    return reasons
