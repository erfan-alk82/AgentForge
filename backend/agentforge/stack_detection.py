"""Which technologies a workspace uses, read from a few manifest files (#95, ADR 0035).

Only the files named below are read, in the workspace root and its immediate
subfolders, each with a size limit. Nothing is run. File content is untrusted: it is
only compared with the fixed names here, so no text from a file reaches the result.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any

from agentforge.errors import AppError
from agentforge.workspace_insights import inside

MAX_MANIFEST_BYTES = 200_000
MAX_SUBFOLDERS = 20
MAX_ENTRIES_LOOKED_AT = 500
SKIPPED_FOLDERS = frozenset({"node_modules", "venv", "dist", "build", "target", "vendor"})
REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")

# Most specific first: that is the order suggestions are offered in. The values are the
# words looked for in a skill's name or tags.
TECHNOLOGIES: dict[str, tuple[str, ...]] = {
    "fastapi": ("fastapi",),
    "django": ("django",),
    "flask": ("flask",),
    "nextjs": ("nextjs",),
    "react-native": ("react-native",),
    "react": ("react",),
    "vue": ("vue",),
    "svelte": ("svelte",),
    "angular": ("angular",),
    "nestjs": ("nestjs",),
    "express": ("express",),
    "springboot": ("springboot", "spring-boot"),
    "laravel": ("laravel",),
    "rails": ("rails",),
    "pytorch": ("pytorch",),
    "playwright": ("playwright", "e2e"),
    "tailwind": ("tailwind",),
    "vite": ("vite",),
    "vitest": ("vitest",),
    "jest": ("jest",),
    "typescript": ("typescript",),
    "javascript": ("javascript",),
    "python": ("python",),
    "rust": ("rust",),
    "golang": ("golang",),
    "kotlin": ("kotlin",),
    "java": ("java",),
    "php": ("php",),
    "ruby": ("ruby",),
    "docker": ("docker",),
}

# Dependency name in a manifest -> technology.
NPM_PACKAGES = {
    "next": "nextjs",
    "react-native": "react-native",
    "react": "react",
    "vue": "vue",
    "svelte": "svelte",
    "@angular/core": "angular",
    "@nestjs/core": "nestjs",
    "express": "express",
    "@playwright/test": "playwright",
    "playwright": "playwright",
    "tailwindcss": "tailwind",
    "vite": "vite",
    "vitest": "vitest",
    "jest": "jest",
    "typescript": "typescript",
}
PYTHON_PACKAGES = {"fastapi": "fastapi", "django": "django", "flask": "flask", "torch": "pytorch"}


@dataclass(frozen=True)
class Technology:
    name: str
    # Why it was detected, e.g. "frontend/package.json depends on react".
    evidence: str


# (technology, dependency that showed it; None when the file itself is the evidence)
Found = Iterator[tuple[str, str | None]]


def _json_object(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _keys(value: object) -> list[str]:
    return [str(key) for key in value] if isinstance(value, dict) else []


def _package_json(text: str) -> Found:
    yield "javascript", None
    data = _json_object(text)
    for section in ("dependencies", "devDependencies", "peerDependencies"):
        for name in _keys(data.get(section)):
            if name in NPM_PACKAGES:
                yield NPM_PACKAGES[name], name


def _python_dependencies(requirements: Iterable[object]) -> Found:
    for requirement in requirements:
        match = REQUIREMENT_NAME.match(str(requirement))
        name = match.group(1).lower() if match else ""
        if name in PYTHON_PACKAGES:
            yield PYTHON_PACKAGES[name], name


def _pyproject(text: str) -> Found:
    yield "python", None
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError):
        return
    project = data.get("project")
    project = project if isinstance(project, dict) else {}
    lists = [project.get("dependencies")]
    for groups in (project.get("optional-dependencies"), data.get("dependency-groups")):
        if isinstance(groups, dict):
            lists.extend(groups.values())
    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    if isinstance(poetry, dict):
        lists.append(_keys(poetry.get("dependencies")))
    for requirements in lists:
        if isinstance(requirements, list):
            yield from _python_dependencies(requirements)


def _requirements(text: str) -> Found:
    yield "python", None
    yield from _python_dependencies(text.splitlines())


def _composer(text: str) -> Found:
    yield "php", None
    if "laravel/framework" in _keys(_json_object(text).get("require")):
        yield "laravel", "laravel/framework"


def _gemfile(text: str) -> Found:
    yield "ruby", None
    if re.search(r"""^\s*gem\s+["']rails["']""", text, re.M):
        yield "rails", "rails"


def _jvm(language: str) -> Callable[[str], Found]:
    def read(text: str) -> Found:
        yield language, None
        if "spring-boot" in text or "org.springframework" in text:
            yield "springboot", "spring-boot"

    return read


def _present(technology: str) -> Callable[[str], Found]:
    def read(_text: str) -> Found:
        yield technology, None

    return read


MANIFESTS: dict[str, Callable[[str], Found]] = {
    "package.json": _package_json,
    "tsconfig.json": _present("typescript"),
    "pyproject.toml": _pyproject,
    "requirements.txt": _requirements,
    "Cargo.toml": _present("rust"),
    "go.mod": _present("golang"),
    "pom.xml": _jvm("java"),
    "build.gradle": _jvm("java"),
    "build.gradle.kts": _jvm("kotlin"),
    "composer.json": _composer,
    "Gemfile": _gemfile,
    "Dockerfile": _present("docker"),
    "docker-compose.yml": _present("docker"),
    "compose.yaml": _present("docker"),
}


def detect_stack(root: Path) -> list[Technology]:
    """Technologies found, most specific first. Blocking: call it from a worker thread."""
    found: dict[str, str] = {}
    for folder in ("", *_subfolders(root)):
        for manifest, read in MANIFESTS.items():
            relative = f"{folder}/{manifest}" if folder else manifest
            text = _read(root, relative)
            if text is None:
                continue
            for technology, dependency in read(text):
                why = f"depends on {dependency}" if dependency else "is present"
                found.setdefault(technology, f"{relative} {why}")
    return [Technology(name, found[name]) for name in TECHNOLOGIES if name in found]


def _subfolders(root: Path) -> list[str]:
    try:
        entries = sorted(islice(root.iterdir(), MAX_ENTRIES_LOOKED_AT), key=lambda p: p.name)
        folders = [
            entry.name
            for entry in entries
            if not entry.name.startswith(".")
            and entry.name not in SKIPPED_FOLDERS
            and not entry.is_symlink()
            and entry.is_dir()
        ]
    except OSError:
        return []
    return folders[:MAX_SUBFOLDERS]


def _read(root: Path, relative: str) -> str | None:
    """A manifest's text, or None: missing, too large, unreadable or outside the workspace."""
    try:
        path = inside(root, relative)
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            data = handle.read(MAX_MANIFEST_BYTES + 1)
    except (OSError, AppError):
        return None
    if len(data) > MAX_MANIFEST_BYTES:
        return None
    return data.decode("utf-8-sig", errors="replace")
