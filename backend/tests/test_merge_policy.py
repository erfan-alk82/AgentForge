"""When a published change may merge by itself (#91)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.merge_policy import MAX_CHANGED_LINES, decide, is_protected

PULL = {"draft": False, "mergeable": True, "changed_files": 1, "additions": 3, "deletions": 1}
FILES = [{"filename": "src/text.py", "status": "modified"}]


def _decide(policy: str = "low_risk", files: Any = None, protected: Any = (), **pull: Any) -> list:
    return decide(policy, protected, {**PULL, **pull}, FILES if files is None else files)


def test_the_default_policy_never_merges() -> None:
    assert _decide("manual") != []


def test_a_small_change_may_merge() -> None:
    assert _decide() == []


@pytest.mark.parametrize(
    "pull",
    [
        {"draft": True},
        {"mergeable": None},
        {"changed_files": 2},
        {"additions": MAX_CHANGED_LINES + 1},
        {"deletions": None},
    ],
)
def test_anything_uncertain_waits(pull: dict) -> None:
    assert _decide(**pull) != []


@pytest.mark.parametrize(
    "name",
    [".github/workflows/ci.yml", "backend/pyproject.toml", "app/auth/login.py", "run.sh"],
)
def test_built_in_protected_paths_always_wait(name: str) -> None:
    assert _decide(files=[{"filename": name, "status": "modified"}]) != []


def test_a_project_protects_more_paths_including_renames() -> None:
    assert is_protected("src/billing/total.py", ["src/billing"])
    moved = {"filename": "src/new.py", "status": "renamed", "previous_filename": "src/billing/a.py"}

    assert any("Protected" in r for r in _decide(files=[moved], protected=["src/billing"]))


def test_the_policy_is_saved_on_the_project(client: TestClient) -> None:
    project = client.get("/api/v1/projects").json()[0]
    assert project["merge_policy"] == "manual"

    saved = client.patch(
        f"/api/v1/projects/{project['id']}",
        json={"merge_policy": "low_risk", "protected_paths": ["src/billing"]},
    ).json()

    assert saved["merge_policy"] == "low_risk" and saved["protected_paths"] == ["src/billing"]
