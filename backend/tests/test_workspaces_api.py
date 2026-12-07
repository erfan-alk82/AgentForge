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


def _workspace(api: TestClient, path: Path, name: str = "A") -> dict:
    return api.post("/api/v1/workspaces", json={"name": name, "path": str(path)}).json()


def test_choose_another_default_workspace(api: TestClient, roots: Path) -> None:
    other = _workspace(api, roots / "project-b", "B")

    chosen = api.patch(
        f"/api/v1/workspaces/{other['id']}", json={"name": "B", "is_default": True}
    ).json()
    listed = {w["name"]: w["is_default"] for w in api.get("/api/v1/workspaces").json()}

    assert chosen["is_default"] is True
    assert listed == {"Default": False, "B": True}
    assert api.delete(f"/api/v1/workspaces/{other['id']}").status_code == 409


def test_overview_files_preview_and_find(api: TestClient, roots: Path) -> None:
    project = roots / "project-a"
    (project / "src" / "app.py").write_bytes(b"print('hi')\n")
    (project / "logo.bin").write_bytes(b"\x00\x01\x02")
    ws = _workspace(api, project)
    base = f"/api/v1/workspaces/{ws['id']}"

    overview = api.get(f"{base}/overview").json()
    top = api.get(f"{base}/files").json()
    nested = api.get(f"{base}/files", params={"path": "src"}).json()
    text = api.get(f"{base}/file", params={"path": "src/app.py"}).json()
    binary = api.get(f"{base}/file", params={"path": "logo.bin"}).json()
    escape = api.get(f"{base}/file", params={"path": "../project-b"})
    found = api.get(f"{base}/find", params={"q": "*.py"}).json()

    assert overview["exists"] and overview["stats"]["files"] == 2
    assert overview["stats"]["engine"] in ("python", "rust")
    assert overview["run_count"] == 0 and overview["recent_runs"] == []
    assert [(e["name"], e["kind"]) for e in top["entries"]] == [
        ("src", "dir"),
        ("logo.bin", "file"),
    ]
    assert [e["path"] for e in nested["entries"]] == ["src/app.py"]
    assert text["text"] == "print('hi')\n" and not text["binary"]
    assert binary["binary"] and binary["text"] is None
    assert escape.status_code == 403
    assert found["paths"] == ["src/app.py"]


def test_overview_counts_runs_in_the_workspace(api: TestClient, roots: Path) -> None:
    ws = _workspace(api, roots / "project-a")
    provider = api.post(
        "/api/v1/providers",
        json={"name": "L", "kind": "openai_compatible", "base_url": "http://l/v1", "model": "m"},
    ).json()["id"]
    run = api.post(
        "/api/v1/runs", json={"task": "hi", "provider_id": provider, "workspace_id": ws["id"]}
    ).json()
    for _ in range(200):
        if api.get(f"/api/v1/runs/{run['id']}").json()["status"] == "completed":
            break

    overview = api.get(f"/api/v1/workspaces/{ws['id']}/overview").json()

    assert overview["run_count"] == 1
    assert overview["recent_runs"][0]["id"] == run["id"]


def test_clone_validates_repo_and_destination(api: TestClient, roots: Path) -> None:
    bad_repo = api.post(
        "/api/v1/workspaces/clone", json={"repo": "not a repo", "parent": str(roots)}
    )
    outside = api.post(
        "/api/v1/workspaces/clone", json={"repo": "octo/hello", "parent": str(roots.parent)}
    )
    exists = api.post(
        "/api/v1/workspaces/clone",
        json={"repo": "octo/project-a", "parent": str(roots)},
    )
    bad_folder = api.post(
        "/api/v1/workspaces/clone",
        json={"repo": "octo/hello", "parent": str(roots), "folder": "../x"},
    )

    assert bad_repo.status_code == 400
    assert outside.status_code == 400
    assert exists.status_code == 409
    assert bad_folder.status_code == 400
