# ruff: noqa: F811  (the imported `api` fixture)
"""Starting tasks from a label (#207)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_issues import IssueWorld, _events_until, _raw, _setup
from test_pull_requests import _git, api  # noqa: F401  (fixtures)

from agentforge.config import Settings

LABEL = "/api/v1/settings/github/repos/octo/app/label"


class LabelWorld(IssueWorld):
    def __init__(self) -> None:
        super().__init__()
        self.labelled: dict[int, tuple[int, str]] = {}  # issue -> (event id, who)

    def github(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/repos/octo/app/issues" and "labels" in request.url.params:
            found = [_raw(number=n) for n in self.labelled]
            return httpx.Response(200, json=found)
        if path.endswith("/events"):
            event_id, who = self.labelled[int(path.split("/")[-2])]
            event = {"id": event_id, "event": "labeled", "actor": {"login": who}}
            event["label"] = {"name": "agentforge"}
            return httpx.Response(200, json=[event])
        if path.endswith("/permission"):
            level = "write" if path.split("/")[-2] == "writer" else "read"
            return httpx.Response(200, json={"permission": level})
        if path.startswith("/repos/octo/app/issues/") and path.split("/")[-1].isdigit():
            return httpx.Response(200, json=_raw(number=int(path.split("/")[-1])))
        return super().github(request)


@pytest.fixture
def world() -> LabelWorld:
    return LabelWorld()


def _runs(api: TestClient) -> list[dict[str, Any]]:
    return api.get("/api/v1/runs").json()


def _tick(api: TestClient) -> None:
    api.portal.call(api.app.state.labels.tick)  # type: ignore[union-attr,attr-defined]


def _on(api: TestClient, settings: Settings, provider: str, per_day: int = 1) -> None:
    folder = str(settings.default_workspace)
    _git(
        settings.default_workspace, "remote", "set-url", "origin", "https://github.com/octo/app.git"
    )
    linked = api.put(LABEL.removesuffix("/label"), json={"workspace": folder})
    assert linked.status_code == 200, linked.text
    body = {"enabled": True, "provider_id": provider, "per_day": per_day}
    saved = api.put(LABEL, json=body)
    assert saved.status_code == 200, saved.text


def test_only_a_writers_label_starts_once_within_the_daily_limit(
    api: TestClient, world: LabelWorld, settings: Settings
) -> None:
    provider = _setup(api)
    world.labelled = {3: (100, "stranger")}
    _tick(api)
    assert _runs(api) == []  # off until switched on
    _on(api, settings, provider)

    _tick(api)
    assert _runs(api) == [] and "can't write" in api.get(LABEL).json()["last"]

    world.labelled = {3: (101, "writer"), 4: (102, "writer")}
    _tick(api)
    [run] = _runs(api)
    _events_until(api, run["id"], "run.completed")
    _tick(api)  # the same events again, and the limit of one a day

    assert len(_runs(api)) == 1
    assert api.get(LABEL).json()["started_today"] == 1


def test_what_was_started_is_remembered_after_a_restart(
    api: TestClient, world: LabelWorld, settings: Settings
) -> None:
    from agentforge.label_start import LabelStarter

    provider = _setup(api)
    _on(api, settings, provider, per_day=5)
    world.labelled = {3: (101, "writer")}
    _tick(api)
    _events_until(api, _runs(api)[0]["id"], "run.completed")

    again = LabelStarter(api.app.state.services)  # type: ignore[attr-defined]
    api.portal.call(again.tick)  # type: ignore[union-attr]

    assert len(_runs(api)) == 1
