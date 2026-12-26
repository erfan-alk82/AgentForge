"""Tokens and paths for the memory index.

Tokenizing and path normalization happen only here, in Python, so the Python
and Rust index engines always receive identical terms and paths.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import PurePosixPath

from agentforge.agent.errors import WorkspaceError

MIN_TOKEN_CHARS = 2
MAX_PATH_CHARS = 300
# Windows and macOS file systems ignore case, so their paths compare without it.
FOLD_CASE = os.name == "nt" or sys.platform == "darwin"
STOPWORDS = frozenset(
    "a an and are as at be but by for from has have how if in into is it its of on or "
    "that the this to was we were what when which why will with you your not do does".split()
)
_WORD = re.compile(r"[^\W_]+")


def tokens(text: str) -> list[str]:
    """Lowercase words without stopwords; a plural 's' is dropped so 'tokens' finds 'token'."""
    words = []
    for word in _WORD.findall(text.casefold()):
        if len(word) < MIN_TOKEN_CHARS or word in STOPWORDS:
            continue
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.append(word)
    return words


def item_terms(title: str, body: str, paths: list[str]) -> list[str]:
    """Terms of an item: the title counts twice, then the body and the path names."""
    title_terms = tokens(title)
    path_terms = [t for path in paths for t in tokens(path.replace("/", " ").replace(".", " "))]
    return [*title_terms, *title_terms, *tokens(body), *path_terms]


def normalize_path(raw: str) -> str:
    """A workspace-relative path with '/' separators; folders keep a trailing '/'.

    Raises WorkspaceError for absolute paths or paths that leave the workspace.
    """
    text = raw.strip().replace("\\", "/")
    if not is_encodable(text):
        raise WorkspaceError("A memory path contains invalid characters.")
    is_folder = text.endswith("/")
    if not text or len(text) > MAX_PATH_CHARS:
        raise WorkspaceError("A memory path must be 1-300 characters.")
    if text.startswith("/") or re.match(r"^[A-Za-z]:", text):
        raise WorkspaceError(f"Memory paths are relative to the workspace: '{raw}'.")
    parts = [p for p in PurePosixPath(text).parts if p not in ("", ".")]
    if not parts or ".." in parts:
        raise WorkspaceError(f"Memory paths must stay inside the workspace: '{raw}'.")
    joined = "/".join(parts)
    return f"{joined}/" if is_folder else joined


def is_encodable(text: str) -> bool:
    """False for lone surrogates, which SQLite takes but UTF-8 (and Rust) can't."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def covers(item_path: str, query: str) -> bool:
    """True when an item's path is the queried file or a folder that contains it.

    Compared case-insensitively on Windows and macOS, whose file systems are.
    """
    if FOLD_CASE:
        item_path, query = item_path.casefold(), query.casefold()
    folder = item_path.rstrip("/")
    return query.rstrip("/") == folder or query.startswith(f"{folder}/")


def paths_in(text: str) -> list[str]:
    """File-like paths mentioned in free text (e.g. a task), for path-scoped recall."""
    found: list[str] = []
    for match in re.findall(r"[\w./\\-]+\.[A-Za-z0-9]{1,8}\b|[\w.-]+(?:/[\w.-]+)+/?", text):
        try:
            path = normalize_path(match)
        except WorkspaceError:
            continue
        if path not in found:
            found.append(path)
    return found[:10]


_SECRET_NAME = r"[\w-]*(?:api[_-]?key|secret|token|passw(?:or)?d|passwd|credential)[\w-]*[\"']?"
_SECRETS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(rf"(?i){_SECRET_NAME}\s*=\s*[\"']?[^\s\"',;]+"),
    # After a colon only a value with a digit: "token: rotate daily" is a sentence.
    re.compile(rf"(?i){_SECRET_NAME}\s*:\s*[\"']?(?=[^\s\"',;]*\d)[^\s\"',;]{{6,}}"),
    re.compile(r"\b(sk|rk|pk)-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,})"),
    re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
)


def mask_secrets(text: str) -> str:
    """Mask what looks like a credential in prose. A safety net, not a guarantee."""
    for pattern in _SECRETS:
        text = pattern.sub("***", text)
    return text
