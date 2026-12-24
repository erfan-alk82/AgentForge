"""The files in examples/ install through the app, so they cannot go stale."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
PACKAGES = sorted((EXAMPLES / "workflows").glob("*.agentpkg.json"))
SKILLS = sorted(p.parent.name for p in (EXAMPLES / "skills").glob("*/SKILL.md"))


def test_there_are_examples() -> None:
    assert PACKAGES and SKILLS


@pytest.mark.parametrize("path", PACKAGES, ids=lambda p: p.name)
def test_package_installs(client: TestClient, path: Path) -> None:
    document = path.read_text(encoding="utf-8")
    preview = client.post("/api/v1/packages/preview", json={"document": document})
    assert preview.status_code == 200, preview.text

    installed = client.post(
        "/api/v1/packages",
        json={"document": document, "digest": preview.json()["package"]["digest"]},
    )

    assert installed.status_code == 201, installed.text


@pytest.mark.parametrize("name", SKILLS)
def test_skill_installs_from_the_folder(client: TestClient, name: str) -> None:
    source = client.post(
        "/api/v1/skills/sources",
        json={"name": "Examples", "kind": "folder", "location": str(EXAMPLES)},
    )
    assert source.status_code == 201, source.text

    installed = client.post(
        "/api/v1/skills/install", json={"name": name, "source": source.json()["id"]}
    )

    assert installed.status_code == 201, installed.text
    assert installed.json()["name"] == name
    assert installed.json()["description"]
