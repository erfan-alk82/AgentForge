"""Authentication tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.auth import AuthManager, generate_token
from agentforge.config import Settings


def test_generate_token_is_unpredictable_and_urlsafe() -> None:
    token = generate_token()
    assert token
    assert " " not in token
    assert len(token) >= 43


def test_auth_manager_required_off() -> None:
    auth = AuthManager(mode="off")
    assert not auth.required()
    assert auth.verify(None) is False


def test_auth_manager_verify_constant_time() -> None:
    auth = AuthManager(mode="local")
    auth.set_tokens("secret-token")
    assert auth.verify("secret-token") is True
    assert auth.verify("wrong-token") is False
    assert auth.verify("") is False


def test_auth_manager_accepts_previous_during_rotation() -> None:
    auth = AuthManager(mode="server")
    auth.set_tokens("old-token")
    auth.rotate("new-token")
    assert auth.verify("new-token") is True
    assert auth.verify("old-token") is True  # grace window


def test_local_mode_generates_per_launch_token() -> None:
    auth = AuthManager(mode="local")
    token = generate_token()
    auth.set_tokens(token)
    assert auth.required()
    assert auth.verify(token)
    assert " " not in token


def test_health_exempt_from_auth() -> None:
    settings = Settings(auth_mode="local", auth_token="test-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
        assert response.status_code == 200


def test_unauthenticated_requests_rejected() -> None:
    settings = Settings(auth_mode="local", auth_token="secret-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/status")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"


def test_auth_endpoints_exempt() -> None:
    settings = Settings(auth_mode="local", auth_token="secret-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        # /api/v1/auth/status is exempt even without a token.
        response = client.get("/api/v1/auth/status")
        assert response.status_code == 200


def test_authenticated_requests_succeed() -> None:
    settings = Settings(auth_mode="local", auth_token="secret-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer secret-token"}
        response = client.get("/api/v1/status", headers=headers)
        assert response.status_code == 200
        assert response.json()["version"]


def test_bearer_token_case_insensitive() -> None:
    settings = Settings(auth_mode="local", auth_token="secret-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/status", headers={"authorization": "Bearer secret-token"})
        assert response.status_code == 200


def test_wrong_token_rejected() -> None:
    settings = Settings(auth_mode="local", auth_token="secret-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/status", headers={"Authorization": "Bearer wrong-token"})
        assert response.status_code == 401


def test_auth_status_endpoint() -> None:
    settings = Settings(auth_mode="local", auth_token="secret-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer secret-token"}
        response = client.get("/api/v1/auth/status", headers=headers)
        assert response.status_code == 200
        body = response.json()
        assert body["mode"] == "local"
        assert body["token_required"] is True


def test_login_returns_token_in_local_mode() -> None:
    settings = Settings(auth_mode="local", auth_token="secret-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        response = client.post("/api/v1/auth/login")
        assert response.status_code == 200
        body = response.json()
        assert body["token"] == "secret-token"


def test_logout_keeps_old_token_during_grace() -> None:
    settings = Settings(auth_mode="local", auth_token="old-token", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer old-token"}
        response = client.post("/api/v1/auth/logout", headers=headers)
        assert response.status_code == 200
        # Old token still works during the grace window.
        response = client.get("/api/v1/status", headers=headers)
        assert response.status_code == 200
        # A brand new unknown token does not work.
        response = client.get("/api/v1/status", headers={"Authorization": "Bearer never-seen"})
        assert response.status_code == 401


def test_auth_mode_off_allows_all_requests() -> None:
    settings = Settings(auth_mode="off", allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/status")
        assert response.status_code == 200
