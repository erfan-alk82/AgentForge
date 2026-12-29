"""The documented platform matrix (#23) lists what CI runs."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _supported(component: str) -> str:
    guide = (ROOT / "docs/guides/supported-platforms.md").read_text(encoding="utf-8")
    row = next(line for line in guide.splitlines() if line.startswith(f"| {component}"))
    return row.split("|")[2]


def _workflow(name: str) -> str:
    return (ROOT / f".github/workflows/{name}.yml").read_text(encoding="utf-8")


def test_macos_is_tested_without_holding_back_a_version() -> None:
    # The Version workflow tags when CI passes, and macOS machines are often not available.
    assert "macos-" not in _workflow("ci")
    assert "runs-on: macos-latest" in _workflow("macos")
    assert "workflows: [CI]" in _workflow("version")


def test_ci_versions_are_documented_as_supported() -> None:
    workflow = _workflow("ci") + _workflow("macos")
    pythons = set(re.findall(r'python(?:-version)?: \[?"(3\.\d+)"', workflow))
    nodes = set(re.findall(r'node-version: "(\d+)"', workflow))

    assert pythons and nodes
    assert sorted(v for v in pythons if v not in _supported("Python")) == []
    assert sorted(v for v in nodes if v not in _supported("Node.js")) == []
