# ruff: noqa: F811  (the imported `api` fixture)
"""Webhooks, conditional requests, label options and planning imports (#207)."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_issues import _events_until, _raw, _setup
from test_label_start import LABEL, LabelWorld, _on, _runs, _tick
from test_pull_requests import api  # noqa: F401  (fixtures)

from agentforge.config import Settings
from agentforge.github_service import GitHubClient

SECRET = "a-webhook-secret-of-some-length"
HOOK = "/api/v1/webhooks/github"


class AutoWorld(LabelWorld):
    def __init__(self) -> None:
        super().__init__()
        self.comments: list[dict[str, Any]] = []
        self.writes: list[str] = []
        self.lose_reply = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        response = super().__call__(request)
        if request.url.host == "m.test" and request.method == "POST":
            body = json.loads(response.content)
            body["usage"] = {"prompt_tokens": 50, "completion_tokens": 10}
            return httpx.Response(response.status_code, json=body)
        return response

    def github(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if "/comments" in path and method in ("POST", "PATCH"):
            self.writes.append(method)
            body = json.loads(request.content)["body"]
            if method == "POST":
                self.comments.append({"id": 1, "body": body, "user": {"login": "o"}})
            else:
                self.comments[0]["body"] = body
            if self.lose_reply:
                self.lose_reply = False
                raise httpx.ReadError("the reply was lost", request=request)
            return httpx.Response(201, json={})
        if path == "/repos/octo/app/issues/3/comments":
            said = [{**c, "created_at": "x"} for c in self.comments]
            return httpx.Response(200, json=said)
        if path == "/repos/octo/app/issues" and request.url.params.get("milestone") == "2":
            return httpx.Response(200, json=[_raw(number=3), _raw(number=4)])
        if path == "/repos/octo/app/issues/9/sub_issues":
            other = {**_raw(number=8), "repository_url": "https://api.github.test/repos/x/y"}
            return httpx.Response(200, json=[_raw(number=4), other])
        if path == "/repos/octo/app/issues/4/comments":
            return httpx.Response(200, json=[])
        if path == "/repos/octo/app/issues/4/dependencies/blocked_by":
            found = {"number": 3, "repository_url": "https://api.github.test/repos/octo/app"}
            return httpx.Response(200, json=[found])
        if path.endswith(("/timeline", "/dependencies/blocked_by")):
            return httpx.Response(200, json=[])
        if path == "/repos/octo/app/milestones":
            return httpx.Response(200, json=[{"number": 2, "title": "v1", "open_issues": 2}])
        if path == "/graphql":
            return httpx.Response(200, json={"errors": [{"message": "no"}]})
        return super().github(request)


@pytest.fixture
def world() -> AutoWorld:
    return AutoWorld()


def _signed(body: bytes, secret: str = SECRET) -> dict[str, str]:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {"x-hub-signature-256": f"sha256={digest}", "x-github-delivery": "d-1"}


def test_the_signature_matches_githubs_own_example() -> None:
    headers = _signed(b"Hello, World!", "It's a Secret to Everybody")
    assert headers["x-hub-signature-256"].endswith(
        "757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"
    )


def test_a_delivery_is_only_a_signed_hint_taken_once(api: TestClient, world: AutoWorld) -> None:
    body = b'{"action": "labeled", "repository": {"full_name": "octo/app"}}'
    off = api.post(HOOK, content=body, headers=_signed(body))
    saved = api.put("/api/v1/integrations/github/webhook", json={"secret": SECRET})
    assert off.status_code == 404 and saved.json() == {"enabled": True}
    assert SECRET not in api.get("/api/v1/integrations/github/webhook").text

    forged = api.post(HOOK, content=body, headers=_signed(body, "another-secret-value-here"))
    unsigned = api.post(HOOK, content=body)
    first = api.post(HOOK, content=body, headers=_signed(body))
    again = api.post(HOOK, content=body, headers=_signed(body))

    assert forged.status_code == 401 and unsigned.status_code == 401
    api.headers.clear()  # GitHub has no AgentForge credentials
    api.cookies.clear()
    signed = _signed(b"{}") | {"x-github-delivery": "d-2"}
    unknown = api.post(HOOK, content=b"{}", headers=signed)
    assert unknown.status_code == 202, unknown.text

    assert first.json() == {"result": "accepted"} and again.json() == {"result": "repeated"}
    assert _runs(api) == []  # nothing in a delivery starts anything by itself


def _rule(api: TestClient, settings: Settings, provider: str, **extra: Any) -> None:
    _on(api, settings, provider, per_day=5)
    body = {"enabled": True, "provider_id": provider, "per_day": 5, **extra}
    saved = api.put(LABEL, json=body)
    assert saved.status_code == 200, saved.text


@pytest.mark.parametrize("mode", ["allowed", "ask"])
def test_the_progress_comment_is_one_comment_and_needs_comments_allowed(
    api: TestClient, world: AutoWorld, settings: Settings, mode: str
) -> None:
    provider = _setup(api)
    _rule(api, settings, provider, progress_comment=True)
    rules = {"workspace": str(settings.default_workspace)}
    rules_body = {**rules, "settings": {"actions": {"comment": mode}}}
    assert api.put(LABEL.removesuffix("/label"), json=rules_body).status_code == 200
    world.labelled = {3: (101, "writer")}

    _tick(api)
    _events_until(api, _runs(api)[0]["id"], "run.completed")
    _tick(api)
    _tick(api)

    if mode == "ask":
        assert world.writes == []
    else:
        assert len(world.comments) == 1 and "finished" in world.comments[0]["body"]
        assert world.writes.count("POST") == 1


def test_the_progress_comment_says_when_a_person_must_approve(
    api: TestClient, world: AutoWorld, settings: Settings
) -> None:
    provider = _setup(api)
    _rule(api, settings, provider, progress_comment=True)
    rules = {"workspace": str(settings.default_workspace)}
    body = {**rules, "settings": {"actions": {"comment": "allowed"}}}
    assert api.put(LABEL.removesuffix("/label"), json=body).status_code == 200
    world.calls = [("write_file", {"path": "a.txt", "content": "x"})]
    world.labelled = {3: (101, "writer")}

    _tick(api)
    _events_until(api, _runs(api)[0]["id"], "approval.requested")
    _tick(api)

    assert "waiting for a person" in world.comments[0]["body"]


def test_board_mode_adds_the_issue_and_starts_nothing(
    api: TestClient, world: AutoWorld, settings: Settings
) -> None:
    provider = _setup(api)
    _rule(api, settings, provider, mode="board")
    world.labelled = {3: (101, "writer")}

    _tick(api)
    _tick(api)

    assert _runs(api) == []
    assert [t["status"] for t in api.get("/api/v1/tasks").json()] == ["todo"]
    refused = api.post(
        "/api/v1/repos/octo/app/issues/3/claim/preview", json={"label": "agentforge"}
    )
    assert refused.json()["error"]["code"] == "trigger_label"


def test_a_used_up_token_budget_starts_nothing(
    api: TestClient, world: AutoWorld, settings: Settings
) -> None:
    provider = _setup(api)
    _rule(api, settings, provider, tokens_per_day=1)
    world.labelled = {3: (101, "writer")}
    _tick(api)
    _events_until(api, _runs(api)[0]["id"], "run.completed")
    world.labelled = {3: (101, "writer"), 4: (102, "writer")}

    _tick(api)

    assert len(_runs(api)) == 1
    assert "budget" in api.get(LABEL).json()["last"]


def test_a_milestone_and_an_epic_become_tasks_in_blocked_by_order(
    api: TestClient, world: AutoWorld, settings: Settings
) -> None:
    provider = _setup(api)
    _on(api, settings, provider)
    url = "/api/v1/repos/octo/app/planning"

    shown = api.get(url).json()
    done = api.post(f"{url}/import", json={"provider_id": provider, "milestone": 2})
    again = api.post(f"{url}/import", json={"provider_id": provider, "epic": 9})

    assert shown["milestones"][0]["title"] == "v1" and shown["projects"] is None
    assert done.status_code == 201, done.text
    assert len(done.json()) == 2 and again.json()[0]["id"] == done.json()[1]["id"]
    assert len(api.get("/api/v1/tasks").json()) == 2 and _runs(api) == []


@pytest.mark.anyio
async def test_an_unchanged_answer_is_asked_for_conditionally() -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.headers.get("if-none-match", ""))
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, json=[1], headers={"etag": '"v1"'})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        client = GitHubClient(http, "token-for-etags", api_base="https://api.conditional.test")
        first = await client.request("GET", "/repos/octo/app/issues")
        second = await client.request("GET", "/repos/octo/app/issues")
        other = GitHubClient(http, "another-token", api_base="https://api.conditional.test")
        await other.request("GET", "/repos/octo/app/issues")

    assert first == second == [1]
    assert asked == ["", '"v1"', ""]  # one account's answers are never another's
