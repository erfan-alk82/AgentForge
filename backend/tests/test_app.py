from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_status_never_claims_a_command_sandbox(client: TestClient) -> None:
    body = client.get("/api/v1/status").json()

    assert body["command_sandbox"] == "none"
    assert body["command_cleanup"] in ("process group", "job object")


def test_status_reports_version_and_provider_count(client: TestClient) -> None:
    response = client.get("/api/v1/status")

    body = response.json()
    assert response.status_code == 200
    assert body["provider_count"] == 0
    assert body["version"]


def test_rejects_unknown_host_header(client: TestClient) -> None:
    response = client.get("/health", headers={"host": "evil.example"})

    assert response.status_code == 400


def test_rejects_unsafe_request_from_foreign_origin(client: TestClient) -> None:
    response = client.post("/api/v1/providers", json={}, headers={"origin": "https://evil.example"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden_origin"
