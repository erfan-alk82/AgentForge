"""Skill suggestions from stack detection (#95): offered, explained, never auto-installed."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.skill_sources import CatalogEntry
from agentforge.skill_suggestions import match_skills
from agentforge.stack_detection import MAX_MANIFEST_BYTES, Technology, detect_stack

SKILLS = ["docker-patterns", "go-to-market", "react-patterns", "react-testing", "seo"]


class FakeSource:
    def __init__(self) -> None:
        self.up = True
        self.requests: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        if not self.up:
            return httpx.Response(503)
        if request.url.path.endswith("/contents/skills"):
            return httpx.Response(200, json=[{"name": n, "type": "dir"} for n in SKILLS])
        return httpx.Response(404)


@pytest.fixture
def source() -> FakeSource:
    return FakeSource()


@pytest.fixture
def api(settings: Settings, source: FakeSource) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(source.handle))
    with TestClient(create_app(settings, http)) as client:
        yield client


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _react(root: Path) -> None:
    _write(root, "web/package.json", json.dumps({"dependencies": {"react": "19"}}))


def _workspace(api: TestClient) -> str:
    [workspace] = api.get("/api/v1/workspaces").json()
    return f"/api/v1/workspaces/{workspace['id']}/skill-suggestions"


# -- detection ---------------------------------------------------------------------


def test_detects_the_stack_from_manifests_in_the_root_and_subfolders(tmp_path: Path) -> None:
    _write(tmp_path, "backend/pyproject.toml", '[project]\ndependencies = ["fastapi>=0.1"]\n')
    _write(tmp_path, "frontend/package.json", '{"devDependencies": {"typescript": "5"}}')
    _write(tmp_path, "Dockerfile", "FROM python")
    found = {t.name: t.evidence for t in detect_stack(tmp_path)}
    assert list(found) == ["fastapi", "typescript", "javascript", "python", "docker"]
    assert found["fastapi"] == "backend/pyproject.toml depends on fastapi"
    assert found["docker"] == "Dockerfile is present"


def test_hostile_deep_and_oversized_manifests_are_harmless(tmp_path: Path) -> None:
    _write(tmp_path, "package.json", '{"dependencies": ["react"], "x": ')
    _write(tmp_path, "pyproject.toml", "not = [toml")
    _write(tmp_path, "a/b/Cargo.toml", "[package]")
    _write(tmp_path, "node_modules/go.mod", "module x")
    _write(tmp_path, "composer.json", " " * (MAX_MANIFEST_BYTES + 1))
    assert [t.name for t in detect_stack(tmp_path)] == ["javascript", "python"]


def test_a_manifest_linking_outside_the_workspace_is_not_read(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    (tmp_path / "outside.json").write_text('{"dependencies": {"react": "1"}}', encoding="utf-8")
    try:
        (root / "package.json").symlink_to(tmp_path / "outside.json")
    except OSError:
        pytest.skip("This account can't create symlinks.")
    assert detect_stack(root) == []


def test_matching_uses_whole_words_of_names_and_tags() -> None:
    entries = [
        CatalogEntry("s", "javascript-style", "u", "All about java"),
        CatalogEntry("s", "house-rules", "u", tags=("Java",)),
        CatalogEntry("s", "spring-boot-patterns", "u"),
    ]
    stack = [Technology("springboot", "why"), Technology("java", "why")]
    found = [s.name for s in match_skills(stack, entries, set())]
    assert found == ["spring-boot-patterns", "house-rules"]
    assert match_skills(stack, entries, {("s", "house-rules")})[-1].name != "house-rules"


# -- API -----------------------------------------------------------------------------


def test_nothing_detected_is_quiet_and_contacts_no_source(
    api: TestClient, source: FakeSource
) -> None:
    url = _workspace(api)
    source.requests.clear()
    assert api.get(url).json() == []
    assert source.requests == []


def test_suggests_with_a_reason_and_installs_nothing(api: TestClient, settings: Settings) -> None:
    url = _workspace(api)
    _react(settings.default_workspace)
    found = api.get(url).json()
    assert [s["name"] for s in found] == ["react-patterns", "react-testing"]
    assert found[0]["source"] == "ecc"
    assert found[0]["reason"] == "web/package.json depends on react"
    assert api.get("/api/v1/skills").json() == []


def test_installed_and_dismissed_skills_are_not_suggested(
    api: TestClient, settings: Settings
) -> None:
    url = _workspace(api)
    _react(settings.default_workspace)
    mine = {"name": "react-patterns", "description": "Mine", "body": "Use hooks."}
    assert api.post("/api/v1/skills", json=mine).status_code == 201
    assert [s["name"] for s in api.get(url).json()] == ["react-testing"]
    body = {"source": "ecc", "name": "react-testing"}
    assert api.post(f"{url}/dismiss", json=body).status_code == 204
    assert api.get(url).json() == []


def test_an_unreachable_source_does_not_break_opening(
    api: TestClient, settings: Settings, source: FakeSource
) -> None:
    url = _workspace(api)
    _react(settings.default_workspace)
    source.up = False
    response = api.get(url)
    assert (response.status_code, response.json()) == (200, [])
    overview = api.get(url.replace("skill-suggestions", "overview"))
    assert overview.status_code == 200
