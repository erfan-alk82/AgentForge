#!/usr/bin/env python3
"""Check that every component declares the same version, and optionally that it matches a tag.

    python scripts/check_version.py          # the versions agree
    python scripts/check_version.py v0.2.0   # ...and they are 0.2.0
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def versions(root: Path = ROOT) -> dict[str, str]:
    def toml(path: str, table: str) -> str:
        data = tomllib.loads((root / path).read_text(encoding="utf-8"))
        return str(data[table]["version"])

    init = (root / "backend/agentforge/__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__ = "([^"]+)"', init, re.MULTILINE)
    package = json.loads((root / "frontend/package.json").read_text(encoding="utf-8"))
    return {
        "backend/pyproject.toml": toml("backend/pyproject.toml", "project"),
        "backend/agentforge/__init__.py": match.group(1) if match else "missing",
        "frontend/package.json": str(package["version"]),
        "rust/agentforge-core/Cargo.toml": toml("rust/agentforge-core/Cargo.toml", "package"),
        "rust/agentforge-core/pyproject.toml": toml(
            "rust/agentforge-core/pyproject.toml", "project"
        ),
    }


def problems(found: dict[str, str], tag: str | None) -> list[str]:
    expected = tag.removeprefix("v") if tag else next(iter(found.values()))
    return [
        f"{path} says {version}, expected {expected}"
        for path, version in found.items()
        if version != expected
    ]


def main(argv: list[str]) -> int:
    found = versions()
    wrong = problems(found, argv[0] if argv else None)
    for line in wrong:
        print(line, file=sys.stderr)
    if not wrong:
        print(f"All components are at {next(iter(found.values()))}.")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
