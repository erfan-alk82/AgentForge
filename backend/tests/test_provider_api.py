from __future__ import annotations

import dataclasses
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings

SECRET = "sk-test-1234567890abcd"
PAYLOAD = {
    "name": "Local",
    "kind": "openai_compatible",
    "base_url": "http://localhost:11434/v1",
    "model": "llama3.1",
    "api_key": SECRET,
}


def _model_replies_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(_model_replies_ok))
    with TestClient(create_app(settings, http)) as client:
        yield client


def test_create_provider_never_returns_the_api_key(api: TestClient) -> None:
    response = api.post("/api/v1/providers", json=PAYLOAD)

    body = response.json()
    assert response.status_code == 201
    assert body["has_api_key"] is True
    assert body["api_key_hint"] == "…abcd"
    assert SECRET not in response.text
    assert SECRET not in api.get("/api/v1/providers").text


def test_update_keeps_key_unless_cleared(api: TestClient) -> None:
    provider_id = api.post("/api/v1/providers", json=PAYLOAD).json()["id"]
    update = {**PAYLOAD, "api_key": None, "model": "qwen"}

    kept = api.put(f"/api/v1/providers/{provider_id}", json=update).json()
    cleared = api.put(
        f"/api/v1/providers/{provider_id}", json={**update, "clear_api_key": True}
    ).json()

    assert kept["model"] == "qwen"
    assert kept["has_api_key"] is True
    assert cleared["has_api_key"] is False


def test_rejects_invalid_base_url(api: TestClient) -> None:
    response = api.post("/api/v1/providers", json={**PAYLOAD, "base_url": "file:///etc/passwd"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert SECRET not in response.text


def test_connection_test_reports_model_reply(api: TestClient) -> None:
    provider_id = api.post("/api/v1/providers", json=PAYLOAD).json()["id"]

    result = api.post(f"/api/v1/providers/{provider_id}/test").json()

    assert result["ok"] is True
    assert "OK" in result["message"]


def test_delete_then_get_missing_provider_returns_404(api: TestClient) -> None:
    provider_id = api.post("/api/v1/providers", json=PAYLOAD).json()["id"]

    assert api.delete(f"/api/v1/providers/{provider_id}").status_code == 204
    response = api.delete(f"/api/v1/providers/{provider_id}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "provider_not_found"


def _unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


@pytest.mark.parametrize(("in_container", "hinted"), [(True, True), (False, False)])
def test_connection_test_explains_localhost_inside_docker(
    settings: Settings, in_container: bool, hinted: bool
) -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(_unreachable))
    docker_settings = dataclasses.replace(settings, in_container=in_container)
    with TestClient(create_app(docker_settings, http)) as client:
        provider_id = client.post("/api/v1/providers", json=PAYLOAD).json()["id"]

        result = client.post(f"/api/v1/providers/{provider_id}/test").json()

    assert result["ok"] is False
    assert ("host.docker.internal" in result["message"]) is hinted
