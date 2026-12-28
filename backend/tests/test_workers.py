"""One task by the native loop and by an external CLI, behind the same interface (#87)."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agentforge.agent import workers
from agentforge.app import create_app
from agentforge.config import Settings

# Reads the prompt from standard input and leaves a file, as a coding agent would.
FAKE_CLI = (
    "import os,sys,pathlib; prompt=sys.stdin.read(); "
    "pathlib.Path('done.txt').write_text(prompt, encoding='utf-8'); "
    "print('leaked' if any(k.startswith('AGENTFORGE_') for k in os.environ) else 'clean')"
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = workers.WorkerSpec("fake", "Fake CLI", (sys.executable, "-c", FAKE_CLI), "Nothing.")
    monkeypatch.setitem(workers.SPECS, "fake", spec)


@pytest.fixture
def api(settings: Settings, fake: None) -> Any:
    settings.default_workspace.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(settings.default_workspace)], check=True)
    enabled = Settings(**{**settings.__dict__, "external_workers": ("fake",)})
    with TestClient(create_app(enabled)) as client:
        yield client


def _provider(api: TestClient) -> str:
    body = {
        "name": "Example",
        "kind": "openai_compatible",
        "base_url": "https://models.example.com/v1",
        "model": "example-model",
    }
    return api.post("/api/v1/providers", json=body).json()["id"]


def _wait_for(api: TestClient, run_id: str, wanted: set[str]) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while True:
        run = api.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] in wanted:
            return run
        assert time.monotonic() < deadline, f"waiting for {wanted}, last {run}"
        time.sleep(0.02)


def _start(api: TestClient, **extra: Any) -> Any:
    body = {"task": "Add a file", "provider_id": _provider(api), "worker": "fake", **extra}
    return api.post("/api/v1/runs", json=body)


def test_the_cli_runs_only_after_approval_even_on_auto(api: TestClient, settings: Settings) -> None:
    auto = {"files": "auto", "commands": "auto", "github": "auto"}
    run = _start(api, permissions=auto).json()
    _wait_for(api, run["id"], {"awaiting_approval"})
    done = settings.default_workspace / "done.txt"
    assert not done.exists()

    [approval] = api.get("/api/v1/approvals", params={"status": "pending"}).json()
    assert approval["tool"] == "external_worker"
    api.post(f"/api/v1/approvals/{approval['id']}", json={"decision": "approve"})

    finished = _wait_for(api, run["id"], {"completed", "failed"})
    assert finished["status"] == "completed", finished["error"]
    assert "clean" in finished["result"] and "done.txt" in finished["result"]
    assert done.read_text(encoding="utf-8").startswith("Add a file")


def test_a_rejected_start_runs_nothing(api: TestClient, settings: Settings) -> None:
    run = _start(api).json()
    _wait_for(api, run["id"], {"awaiting_approval"})
    [approval] = api.get("/api/v1/approvals", params={"status": "pending"}).json()

    api.post(f"/api/v1/approvals/{approval['id']}", json={"decision": "reject"})

    assert _wait_for(api, run["id"], {"completed", "failed"})["status"] == "failed"
    assert not Path(settings.default_workspace / "done.txt").exists()


@pytest.mark.parametrize(
    "extra",
    [
        {"worker": "claude-code"},
        {"mode": "team"},
        {"permissions": {"files": "ask", "commands": "off", "github": "ask"}},
    ],
)
def test_it_is_refused_where_it_may_not_be_used(api: TestClient, extra: dict) -> None:
    assert _start(api, **extra).status_code == 400


def test_the_list_says_what_each_worker_needs(api: TestClient) -> None:
    listed = {w["id"]: w for w in api.get("/api/v1/workers").json()}

    assert listed["fake"]["enabled"] and not listed["claude-code"]["enabled"]
    assert "subscription" in listed["claude-code"]["requires"]
