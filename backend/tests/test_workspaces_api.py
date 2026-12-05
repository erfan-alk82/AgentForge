"""Saved workspaces, roots enforcement and the folder browser."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings


def _final_reply(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": "done"}}]})


@pytest.fixture
def roots(tmp_path: Path) -> Path:
    root = tmp_path / "roots"
    (root / "project-a" / "src").mkdir(parents=True)
    (root / "project-b").mkdir()
    (root / ".hidden").mkdir()
    (root / "notes.txt").write_text("not a folder")
    return root


@pytest.fixture
def api(settings: Settings, roots: Path) -> Iterator[TestClient]:
    bounded = dataclasses.replace(
        settings, default_workspace=roots / "default", workspace_roots=(roots,)
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(_final_reply))
    with TestClient(create_app(bounded, http)) as client:
        yield client


def test_default_workspace_exists_and_cannot_be_removed(api: TestClient) -> None:
    [default] = api.get("/api/v1/workspaces").json()

    assert default["is_default"] is True and default["name"] == "Default"
    response = api.delete(f"/api/v1/workspaces/{default['id']}")
    assert response.status_code == 409


def test_create_rename_and_forget_workspace(api: TestClient, roots: Path) -> None:
    created = api.post(
        "/api/v1/workspaces", json={"name": "A", "path": str(roots / "project-a")}
    ).json()
    duplicate = api.post(
        "/api/v1/workspaces", json={"name": "A2", "path": str(roots / "project-a")}
    )
    renamed = api.patch(f"/api/v1/workspaces/{created['id']}", json={"name": "Alpha"}).json()

    assert duplicate.status_code == 409
    assert renamed["name"] == "Alpha"
    assert api.delete(f"/api/v1/workspaces/{created['id']}").status_code == 204
    assert (roots / "project-a").is_dir(), "forgetting a workspace must not delete files"


def test_create_folder_on_request(api: TestClient, roots: Path) -> None:
    response = api.post(
        "/api/v1/workspaces",
        json={"name": "New", "path": str(roots / "new-app"), "create_folder": True},
    )

    assert response.status_code == 201
    assert (roots / "new-app").is_dir()


def test_rejects_paths_outside_roots_without_creating_them(api: TestClient, tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere"

    response = api.post(
        "/api/v1/workspaces", json={"name": "X", "path": str(outside), "create_folder": True}
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_workspace"
    assert not outside.exists()


def test_runs_cannot_escape_roots_with_a_raw_path(api: TestClient, tmp_path: Path) -> None:
    provider = api.post(
        "/api/v1/providers",
        json={"name": "M", "kind": "openai_compatible", "base_url": "http://m/v1", "model": "m"},
    ).json()

    response = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": provider["id"], "workspace": str(tmp_path)},
    )

    assert response.status_code == 400


def test_run_with_workspace_id_marks_it_recently_used(api: TestClient, roots: Path) -> None:
    workspace = api.post(
        "/api/v1/workspaces", json={"name": "B", "path": str(roots / "project-b")}
    ).json()
    provider = api.post(
        "/api/v1/providers",
        json={"name": "M", "kind": "openai_compatible", "base_url": "http://m/v1", "model": "m"},
    ).json()

    run = api.post(
        "/api/v1/runs",
        json={"task": "t", "provider_id": provider["id"], "workspace_id": workspace["id"]},
    ).json()

    assert run["workspace"] == str((roots / "project-b").resolve())
    first = api.get("/api/v1/workspaces").json()[0]
    assert first["id"] == workspace["id"] and first["last_used_at"] is not None


def test_browse_lists_visible_directories_only(api: TestClient, roots: Path) -> None:
    listing = api.get("/api/v1/workspaces/browse").json()

    names = [d["name"] for d in listing["directories"]]
    assert listing["path"] == str(roots.resolve())
    assert listing["parent"] is None, "cannot browse above the root"
    assert names == ["default", "project-a", "project-b"]
    assert ".hidden" not in json.dumps(listing) and "notes.txt" not in json.dumps(listing)


def test_browse_outside_roots_is_forbidden(api: TestClient, tmp_path: Path) -> None:
    response = api.get("/api/v1/workspaces/browse", params={"path": str(tmp_path)})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "outside_roots"


def test_status_reports_roots(api: TestClient, roots: Path) -> None:
    status = api.get("/api/v1/status").json()

    assert status["workspace_roots"] == [str(roots.resolve())]
