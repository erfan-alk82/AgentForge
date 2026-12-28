"""The released API, configuration and extension contracts (#24)."""

from __future__ import annotations

import copy
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

from agentforge import api_contract, native

ROOT = Path(__file__).resolve().parents[2]


def test_nothing_was_taken_from_the_released_api() -> None:
    broken = api_contract.breaking_changes(
        api_contract.load_snapshot(), api_contract.current_schema()
    )

    assert broken == [], "Breaking API changes, see docs/guides/compatibility.md"


def test_breaking_changes_are_found_and_additions_are_not() -> None:
    old = api_contract.load_snapshot()
    added = copy.deepcopy(old)
    added["paths"]["/api/v1/new"] = {"get": {"responses": {}}}
    removed = copy.deepcopy(old)
    del removed["paths"]["/api/v1/runs"]["post"]
    required = copy.deepcopy(old)
    required["components"]["schemas"]["RunCreate"]["required"].append("workspace")

    assert api_contract.breaking_changes(old, added) == []
    assert "POST /api/v1/runs: removed" in api_contract.breaking_changes(old, removed)
    assert any(
        "workspace became required" in problem
        for problem in api_contract.breaking_changes(old, required)
    )


def test_every_setting_is_documented() -> None:
    source = (ROOT / "backend/agentforge/config.py").read_text(encoding="utf-8")
    guide = (ROOT / "docs/guides/configuration.md").read_text(encoding="utf-8")
    names = set(re.findall(r'"(AGENTFORGE_[A-Z_]+)"', source))

    assert sorted(name for name in names if f"`{name}`" not in guide) == []


def test_an_extension_with_another_interface_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = ModuleType("agentforge_core")
    fake.__api_version__ = native.API_VERSION + 1  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "agentforge_core", fake)

    with pytest.raises(ImportError, match="Rebuild"):
        native.load_core()
