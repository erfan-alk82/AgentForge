"""Release hygiene (#28): all components carry one version."""

from __future__ import annotations

import importlib.util
import json
import tomllib
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str = "check_version") -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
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
    assert check.problems(found, "v1.3.0") == [
        "a says 1.2.3, expected 1.3.0",
        "b says 1.2.3, expected 1.3.0",
    ]


@pytest.mark.parametrize(
    ("messages", "expected"),
    [
        (["fix: a crash"], "1.2.4"),
        (["perf(search): faster"], "1.2.4"),
        (["fix: a crash", "feat(cli): a command", "docs: words"], "1.3.0"),
        (["feat!: another format"], "2.0.0"),
        (["fix(api)!: drop a field"], "2.0.0"),
        (["fix: a crash\n\nBREAKING CHANGE: the file moved"], "2.0.0"),
        (["docs: words", "chore: tidy", "Merge something", "feature: no such type"], None),
        ([], None),
    ],
)
def test_commits_decide_the_next_version(messages: list[str], expected: str | None) -> None:
    assert _load("release").next_version("1.2.3", messages) == expected


def test_the_changelog_section_becomes_the_release() -> None:
    release = _load("release")
    text = (
        "# Changelog\n\n## [Unreleased]\n\n### Fixed\n\n- One.\n\n## [1.0.0] - 2026-01-01\n\nOld.\n"
    )

    done = release.release_changelog(text, "1.0.1", date(2027, 1, 2), "unused")

    assert done == (
        "# Changelog\n\n## [Unreleased]\n\n## [1.0.1] - 2027-01-02\n\n### Fixed\n\n- One.\n"
        "\n## [1.0.0] - 2026-01-01\n\nOld.\n"
    )


def test_an_empty_changelog_section_is_filled_from_the_commits() -> None:
    release = _load("release")
    notes = release.notes_from(["feat(cli): a command", "fix: a crash", "docs: words"])

    done = release.release_changelog("## [Unreleased]\n", "1.1.0", date(2027, 1, 2), notes)

    assert done.endswith("### Added\n\n- A command\n\n### Fixed\n\n- A crash\n")
    with pytest.raises(release.ReleaseError):
        release.release_changelog("no heading\n", "1.1.0", date(2027, 1, 2), notes)


def test_every_file_with_a_version_is_changed(tmp_path: Path) -> None:
    release = _load("release")
    for name, _, _ in release.VERSION_FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text((ROOT / name).read_text(encoding="utf-8"), encoding="utf-8")

    release.set_version(tmp_path, "9.8.7")

    check = _load()
    assert check.problems(check.versions(tmp_path), "v9.8.7") == []
    lock = tomllib.loads((tmp_path / "backend/uv.lock").read_text(encoding="utf-8"))
    ours = {p["name"]: p["version"] for p in lock["package"] if p["name"].startswith("agentforge")}
    assert ours == {"agentforge": "9.8.7", "agentforge-core": "9.8.7"}
    npm = json.loads((tmp_path / "frontend/package-lock.json").read_text(encoding="utf-8"))
    assert (npm["version"], npm["packages"][""]["version"]) == ("9.8.7", "9.8.7")


def test_every_package_says_the_licence_of_the_repository() -> None:
    assert (ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")
    backend = tomllib.loads((ROOT / "backend/pyproject.toml").read_text(encoding="utf-8"))
    core = tomllib.loads((ROOT / "rust/agentforge-core/pyproject.toml").read_text(encoding="utf-8"))
    crate = tomllib.loads((ROOT / "rust/agentforge-core/Cargo.toml").read_text(encoding="utf-8"))
    web = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))

    assert {
        backend["project"]["license"]["text"],
        core["project"]["license"]["text"],
        crate["package"]["license"],
        web["license"],
    } == {"MIT"}
