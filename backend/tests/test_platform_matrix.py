"""The documented platform matrix (#23) lists what CI runs."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _supported(component: str) -> str:
    guide = (ROOT / "docs/guides/supported-platforms.md").read_text(encoding="utf-8")
    row = next(line for line in guide.splitlines() if line.startswith(f"| {component}"))
    return row.split("|")[2]


def test_ci_versions_are_documented_as_supported() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    pythons = set(re.findall(r'python(?:-version)?: \[?"(3\.\d+)"', workflow))
    nodes = set(re.findall(r'node-version: "(\d+)"', workflow))

    assert pythons and nodes
    assert sorted(v for v in pythons if v not in _supported("Python")) == []
    assert sorted(v for v in nodes if v not in _supported("Node.js")) == []
