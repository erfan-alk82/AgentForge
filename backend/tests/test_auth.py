"""API authentication (#69)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentforge import __main__ as cli
from agentforge.app import create_app
from agentforge.auth import (
    MAX_FAILURES,
    AuthService,
    check_mode,
    hash_password,
    verify_password,
)
from agentforge.config import Settings
from agentforge.models import utcnow
from agentforge.storage import SqliteStorage

PASSWORD = "correct horse battery"


@pytest.fixture
def local(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(replace(settings, auth_mode="local"))) as client:
        yield client


@pytest.fixture
def server(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Users mode with one administrator, `ada`."""
    users = replace(settings, auth_mode="users")
    monkeypatch.setattr(cli.Settings, "from_env", classmethod(lambda cls: users))
    monkeypatch.setattr(cli, "_new_password", lambda: PASSWORD)
    assert cli.main(["users", "add", "ada", "--admin"]) == 0
    with TestClient(create_app(users)) as client:
        yield client


def _token(settings_dir: Path) -> str:
    return (settings_dir / "auth-token").read_text(encoding="utf-8")


def _routes(client: TestClient) -> list[tuple[str, str]]:
    schema = client.app.openapi()  # type: ignore[attr-defined]
    return [
        (method.upper(), path.replace("{", "").replace("}", ""))
        for path, operations in schema["paths"].items()
        for method in operations
    ]


def test_every_route_but_health_and_login_needs_credentials(local: TestClient) -> None:
    open_routes = [
        (method, path)
        for method, path in _routes(local)
        if local.request(method, path).status_code != 401
    ]

    # Login refuses the empty request with 422. The webhook checks GitHub's signature itself and
    # does not exist (404) until an administrator has set a secret.
    assert sorted(open_routes) == [
        ("GET", "/health"),
        ("POST", "/api/v1/auth/login"),
        ("POST", "/api/v1/webhooks/github"),
    ]
    assert local.get("/docs").status_code == 401
    assert local.get("/api/v1/nothing-here").status_code == 401


def test_the_local_token_opens_the_api_and_a_wrong_one_does_not(
    local: TestClient, settings: Settings
) -> None:
    token = _token(settings.data_dir)

    ok = local.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"})
    wrong = local.get("/api/v1/status", headers={"Authorization": f"Bearer {token}x"})
    in_url = local.get(f"/api/v1/status?token={token}")

    assert ok.status_code == 200
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "token_required"
    assert in_url.status_code == 401
    me = local.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["user_id"] == "local" and me["mode"] == "local"


def test_each_launch_has_a_new_local_token(settings: Settings) -> None:
    local_settings = replace(settings, auth_mode="local")
    tokens = []
    for _ in range(2):
        with TestClient(create_app(local_settings)):
            tokens.append(_token(settings.data_dir))

    assert tokens[0] != tokens[1]


def test_the_shared_folder_gets_a_token_that_survives_a_restart(
    settings: Settings, tmp_path: Path
) -> None:
    shared = tmp_path / "shared"
    docker = replace(settings, auth_mode="local", auth_shared_dir=str(shared))
    with TestClient(create_app(docker)):
        first = (shared / "token").read_text(encoding="utf-8")
    with TestClient(create_app(docker)):
        second = (shared / "token").read_text(encoding="utf-8")

    assert first == second
    assert f'"Bearer {first}"' in (shared / "auth.conf").read_text(encoding="utf-8")
    with TestClient(create_app(replace(docker, auth_mode="users"))):
        assert not (shared / "auth.conf").exists() and not (shared / "token").exists()


def test_signing_in_sets_a_strict_http_only_cookie(server: TestClient) -> None:
    refused = server.get("/api/v1/status")
    reply = server.post("/api/v1/auth/login", json={"name": "Ada", "password": PASSWORD})

    assert refused.json()["error"]["code"] == "login_required"
    assert reply.status_code == 200 and reply.json()["is_admin"] is True
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert server.get("/api/v1/status").status_code == 200

    assert server.post("/api/v1/auth/logout").status_code == 204
    server.cookies.clear()
    token = reply.json()["token"]
    assert (
        server.get("/api/v1/status", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )


def test_rotating_ends_the_old_token(server: TestClient) -> None:
    old = server.post("/api/v1/auth/login", json={"name": "ada", "password": PASSWORD}).json()

    new = server.post("/api/v1/auth/rotate").json()
    server.cookies.clear()

    def status(token: str) -> int:
        return server.get(
            "/api/v1/status", headers={"Authorization": f"Bearer {token}"}
        ).status_code

    assert status(old["token"]) == 401 and status(new["token"]) == 200


def test_changing_the_password_ends_other_sessions(server: TestClient) -> None:
    other = server.post("/api/v1/auth/login", json={"name": "ada", "password": PASSWORD}).json()
    server.post("/api/v1/auth/login", json={"name": "ada", "password": PASSWORD})

    changed = server.post(
        "/api/v1/auth/password", json={"current": PASSWORD, "new": "another long password"}
    )
    server.cookies.clear()

    assert changed.status_code == 200
    headers = {"Authorization": f"Bearer {other['token']}"}
    assert server.get("/api/v1/status", headers=headers).status_code == 401


def test_repeated_failures_are_throttled(server: TestClient) -> None:
    wrong = {"name": "ada", "password": "not the password"}
    codes = [server.post("/api/v1/auth/login", json=wrong).status_code for _ in range(6)]

    assert codes == [401] * MAX_FAILURES + [429]
    right = {"name": "ada", "password": PASSWORD}
    assert server.post("/api/v1/auth/login", json=right).status_code == 429


def test_passwords_are_salted_hashes() -> None:
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)

    assert first != second and PASSWORD not in first
    assert verify_password(PASSWORD, first) and not verify_password("nope", first)
    assert not verify_password(PASSWORD, "garbage")


@pytest.mark.parametrize(
    ("changes", "ok"),
    [
        ({"auth_mode": "off"}, True),
        ({"auth_mode": "off", "host": "0.0.0.0"}, False),
        ({"auth_mode": "users", "host": "0.0.0.0"}, True),
        ({"auth_mode": "none"}, False),
    ],
)
def test_no_authentication_is_only_for_this_machine(
    settings: Settings, changes: dict[str, str], ok: bool
) -> None:
    changed = replace(settings, **changes)  # type: ignore[arg-type]
    if ok:
        check_mode(changed)
    else:
        with pytest.raises(ValueError, match="AGENTFORGE_"):
            check_mode(changed)


@pytest.mark.anyio
async def test_an_expired_session_is_refused(tmp_path: Path, settings: Settings) -> None:
    storage = SqliteStorage(tmp_path / "a.db")
    try:
        auth = AuthService(storage, replace(settings, auth_mode="users"))
        user = await auth.create_user("bo", PASSWORD)
        token = await auth.new_session(user.id)
        assert await auth.authenticate(token, "") is not None
        await storage.delete_expired_sessions(utcnow() + timedelta(days=30))
        assert await auth.authenticate("", token) is None
    finally:
        storage.close()
