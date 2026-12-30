# ruff: noqa: F811  (the imported `api` fixture)
"""Several connections, the GitHub App, and git against a server on another host (#203)."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import anyio
import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from test_issues import IssueWorld, _setup
from test_pull_requests import api  # noqa: F401  (fixtures)

from agentforge.github_service import GitHubClient, GitHubError
from agentforge.repos import git_env

TOKENS = {"one": "token-of-account-one", "two": "token-of-account-two"}


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
    who = ("-c", "user.name=t", "-c", "user.email=t@example.test")
    done = subprocess.run(
        ["git", *who, "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        timeout=60,
    )
    return done.stdout.strip()


class _GitHost(BaseHTTPRequestHandler):
    """git's own HTTP backend behind a password, one account per repository."""

    root: Path
    seen: list[tuple[str, str]]

    def log_message(self, *args: Any) -> None:
        pass

    def _serve(self) -> None:
        url = urlsplit(self.path)
        name = url.path.split("/")[2].removesuffix(".git").lower()
        sent = self.headers.get("Authorization", "")
        wanted = base64.b64encode(f"x-access-token:{TOKENS[name]}".encode()).decode()
        if sent != f"basic {wanted}":
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="git"')
            self.end_headers()
            return
        self.seen.append((name, self.command))
        length = int(self.headers.get("Content-Length") or 0)
        env = {
            **os.environ,
            "GIT_PROJECT_ROOT": str(self.root),
            "GIT_HTTP_EXPORT_ALL": "1",
            "PATH_INFO": url.path.lower(),
            "QUERY_STRING": url.query,
            "REQUEST_METHOD": self.command,
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(length),
            "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
            "GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
            "REMOTE_USER": "t",
        }
        done = subprocess.run(
            ["git", "http-backend"],
            input=self.rfile.read(length),
            capture_output=True,
            env=env,
            timeout=60,
            check=True,
        )
        head, _, body = done.stdout.partition(b"\r\n\r\n")
        headers = dict(line.split(": ", 1) for line in head.decode().split("\r\n"))
        self.send_response(int(headers.pop("Status", "200").split()[0]))
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _serve


@pytest.fixture
def host(tmp_path: Path) -> Iterator[tuple[str, Path, list[tuple[str, str]]]]:
    root = tmp_path / "served"
    for name in TOKENS:
        bare = root / "octo" / f"{name}.git"
        bare.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
        _git(bare, "config", "http.receivepack", "true")
        seed = tmp_path / f"seed-{name}"
        subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
        _git(seed, "commit", "-q", "--allow-empty", "-m", "start")
        _git(seed, "push", "-q", str(bare), "main")
    handler = type("Host", (_GitHost,), {"root": root, "seen": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", root, handler.seen
    server.shutdown()


def test_clone_and_push_use_each_repositorys_own_connection(
    host: tuple[str, Path, list[tuple[str, str]]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    web, root, seen = host
    # Without this machine's git settings, a refused request fails instead of asking.
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-gitconfig"))
    client = GitHubClient(
        httpx.AsyncClient(), TOKENS["one"], web_url=web, others={"octo/two": TOKENS["two"]}
    )
    for name in TOKENS:
        folder = tmp_path / f"clone-{name}"
        # Written with capitals in the remote, as GitHub shows many names.
        written = f"Octo/{name.title()}"
        url = f"{web}/{written}.git"
        _git(tmp_path, "clone", "-q", url, str(folder), env=client.git_env(written))
        env = anyio.run(git_env, client, folder)  # read back from the folder's own remote
        (folder / "a.txt").write_text(name, encoding="utf-8")
        _git(folder, "add", "a.txt")
        _git(folder, "commit", "-qm", "work")
        _git(folder, "push", "-q", "origin", "main", env=env)
        assert _git(root / "octo" / f"{name}.git", "log", "-1", "--format=%s") == "work"

    assert {name for name, _ in seen} == set(TOKENS)


def test_git_sends_no_key_when_it_cannot_tell_which_or_the_connection_is_gone() -> None:
    client = GitHubClient(httpx.AsyncClient(), "default-key", others={"octo/two": "unavailable"})

    assert client.git_env(None)["GIT_CONFIG_COUNT"] == "0"
    with pytest.raises(GitHubError, match="Choose a connection again"):
        client.git_env("Octo/Two")


class AppWorld(IssueWorld):
    def __init__(self) -> None:
        super().__init__()
        self.used: list[tuple[str, str]] = []
        self.refuse_tokens = False
        self.revoked = 0
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()

    def github(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.used.append((path, request.headers.get("Authorization", "")))
        if path == "/search/issues":
            return httpx.Response(200, json={"items": []})
        if path == "/app-manifests/the-code/conversions":
            return httpx.Response(201, json={"id": 5, "slug": "forge-app", "pem": self.pem})
        if path == "/app/installations":
            return httpx.Response(200, json=[{"id": 77, "account": {"login": "octo"}}])
        if path == "/app/installations/77/access_tokens":
            if self.refuse_tokens:
                return httpx.Response(404, json={"message": "gone"})
            ends = "2099-01-01T00:00:00Z"
            return httpx.Response(201, json={"token": "app-token-secret", "expires_at": ends})
        if path == "/installation/token":
            self.revoked += 1
            return httpx.Response(204)
        if path == "/user" and "second" in request.headers.get("Authorization", ""):
            return httpx.Response(200, json={"login": "company"})
        return super().github(request)


@pytest.fixture
def world() -> AppWorld:
    return AppWorld()


BASE = "/api/v1/integrations/github"


def test_the_app_is_made_installed_used_and_revoked(api: TestClient, world: AppWorld) -> None:
    start = api.post(f"{BASE}/app/start", json={"origin": "http://localhost:5173"}).json()
    manifest = json.loads(start["manifest"])
    assert manifest["redirect_url"] == "http://localhost:5173/?github_app=1"
    assert "hook_attributes" not in manifest and manifest["public"] is False
    wrong = api.post(f"{BASE}/app/complete", json={"code": "the-code", "state": "other"})
    assert wrong.status_code == 409
    done = api.post(f"{BASE}/app/complete", json={"code": "the-code", "state": start["state"]})
    assert done.status_code == 204, done.text
    assert api.get(f"{BASE}/app/installations").json() == [{"id": 77, "account": "octo"}]
    assert api.post(f"{BASE}/app/use", json={"installation_id": 77}).status_code == 204

    shown = api.get(BASE).json()
    listed = api.get(f"{BASE}/connections").text

    assert shown["connected"] and shown["login"] == "forge-app[bot]"
    assert shown["token_hint"] is None
    assert "PRIVATE KEY" not in listed and "app-token-secret" not in listed
    # The rows as they are on disk, on SQLite and on PostgreSQL: nothing readable in them.
    storage = api.app.state.services.storage  # type: ignore[attr-defined]
    rows = api.portal.call(storage._run, "SELECT value FROM app_settings")  # type: ignore[union-attr]
    stored = " ".join(row["value"] for row in rows)
    assert rows
    assert "PRIVATE KEY" not in stored and "app-token-secret" not in stored
    assert api.delete(BASE).status_code == 204 and world.revoked == 1
    assert api.get(BASE).json()["connected"] is False
    # Nothing uses the app any more, so its private key is gone too.
    assert not api.portal.call(storage.get_setting, "github:app")  # type: ignore[union-attr]


def test_a_repository_uses_its_connection_and_a_withdrawn_one_never_falls_back(
    api: TestClient, world: AppWorld
) -> None:
    _setup(api)
    default = "first-token-0000000000"
    second = "second-token-000000000"
    assert api.put(BASE, json={"token": default}).status_code == 200
    add = api.post(f"{BASE}/connections", json={"name": "company", "token": second})
    assert add.status_code == 204, add.text
    chosen = {"repo": "octo/app", "name": "company"}
    assert api.put(f"{BASE}/connections/repo", json=chosen).status_code == 204
    world.used.clear()

    api.get("/api/v1/repos/octo/app/issues/3")

    sent = [auth for path, auth in world.used if path.startswith("/repos/octo/app")]
    assert sent and all(auth == f"Bearer {second}" for auth in sent)
    assert second not in api.get(f"{BASE}/connections").text

    # An app connection that GitHub withdrew: refused, not quietly the default account.
    start = api.post(f"{BASE}/app/start", json={"origin": "http://localhost:5173"}).json()
    api.post(f"{BASE}/app/complete", json={"code": "the-code", "state": start["state"]})
    use = {"installation_id": 77, "name": "bot"}
    world.refuse_tokens = True
    refused = api.post(f"{BASE}/app/use", json=use)
    assert refused.status_code >= 400 and "Connect again" in refused.text


def _two_accounts(api: TestClient) -> tuple[str, str]:
    _setup(api)
    first, second = "first-token-0000000000", "second-token-000000000"
    assert api.put(BASE, json={"token": first}).status_code == 200
    added = api.post(f"{BASE}/connections", json={"name": "company", "token": second})
    assert added.status_code == 204, added.text
    chosen = {"repo": "octo/app", "name": "company"}
    assert api.put(f"{BASE}/connections/repo", json=chosen).status_code == 204
    return first, second


def test_removing_a_connection_never_falls_back_to_the_default(
    api: TestClient, world: AppWorld
) -> None:
    first, _ = _two_accounts(api)
    assert api.delete(f"{BASE}/connections/company").status_code == 204
    world.used.clear()

    refused = api.get("/api/v1/repos/octo/app/issues/3")

    assert refused.status_code >= 400 and "Choose a connection again" in refused.text
    sent = [auth for path, auth in world.used if path.startswith("/repos/octo/app")]
    assert f"Bearer {first}" not in sent
    assert api.get(f"{BASE}/connections").json()["repos"] == {"octo/app": "company"}
    chosen = {"repo": "octo/app", "name": None}
    assert api.put(f"{BASE}/connections/repo", json=chosen).status_code == 204
    assert api.get("/api/v1/repos/octo/app/issues/3").status_code == 200


def test_issue_search_uses_the_repositorys_connection(api: TestClient, world: AppWorld) -> None:
    _, second = _two_accounts(api)
    world.used.clear()

    found = api.get("/api/v1/repos/octo/app/issues", params={"q": "x"})

    assert found.status_code == 200, found.text
    assert [auth for path, auth in world.used if path == "/search/issues"] == [f"Bearer {second}"]


def test_forgetting_the_app_removes_its_key_and_connections(api: TestClient) -> None:
    start = api.post(f"{BASE}/app/start", json={"origin": "http://localhost:5173"}).json()
    api.post(f"{BASE}/app/complete", json={"code": "the-code", "state": start["state"]})
    use = {"installation_id": 77, "name": "bot"}
    assert api.post(f"{BASE}/app/use", json=use).status_code == 204

    assert api.delete(f"{BASE}/app").status_code == 204

    shown = api.get(f"{BASE}/connections").json()
    assert shown["app"] is None and shown["connections"] == []
