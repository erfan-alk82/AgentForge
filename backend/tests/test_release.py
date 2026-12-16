"""Release hygiene (#28): all components carry one version."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_version.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_version", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_component_has_the_same_version() -> None:
    check = _load()
    assert check.problems(check.versions(), None) == []


def test_a_tag_that_does_not_match_is_reported() -> None:
    check = _load()
    found = {"a": "1.2.3", "b": "1.2.3"}
    assert check.problems(found, "v1.2.3") == []
    assert check.problems(found, "v1.3.0") == ["a says 1.2.3, expected 1.3.0",
                                               "b says 1.2.3, expected 1.3.0"]
