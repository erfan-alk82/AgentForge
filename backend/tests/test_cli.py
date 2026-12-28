"""The terminal client (#4), run against the test app."""

from __future__ import annotations

import argparse

import pytest
from fastapi.testclient import TestClient

from agentforge.config import Settings
from agentforge.terminal import resources, tasks
from agentforge.terminal.client import Api, CliError, token_for
from agentforge.terminal.output import clean


def _args(**values: object) -> argparse.Namespace:
    base = {"json": False, "action": "list", "from_file": "", "set": [], "yes": True}
    return argparse.Namespace(**{**base, **values})


def _add_provider(api: Api) -> None:
    resources.manage(
        api,
        _args(
            command="providers",
            action="add",
            set=[
                "name=Example",
                "kind=openai_compatible",
                "base_url=https://models.example.com/v1",
                "model=example-model",
            ],
        ),
    )


def test_add_edit_and_remove_a_provider(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    api = Api(client)
    _add_provider(api)

    resources.manage(
        api, _args(command="providers", action="edit", id="Example", set=["model=other"])
    )
    assert api.get("/api/v1/providers")[0]["model"] == "other"

    resources.manage(api, _args(command="providers", action="remove", id="Example"))
    assert api.get("/api/v1/providers") == []


def test_a_key_is_refused_on_the_command_line() -> None:
    with pytest.raises(CliError, match="command line"):
        resources.parse_fields(["api_key=abc"])


def test_an_api_error_is_one_line(client: TestClient) -> None:
    with pytest.raises(CliError, match=r"\("):
        Api(client).get("/api/v1/runs/missing")


def test_permissions_change_only_what_was_given(client: TestClient) -> None:
    api = Api(client)

    resources.permissions(api, _args(files="off", commands=None, github=None))

    assert api.get("/api/v1/settings/permissions") == {
        "files": "off",
        "commands": "ask",
        "github": "ask",
    }


def test_run_without_a_provider_says_how_to_add_one(client: TestClient) -> None:
    with pytest.raises(CliError, match="providers add"):
        tasks._provider_id(Api(client), "")


def test_control_characters_never_reach_the_terminal() -> None:
    assert clean("a\x1b[2Jb\u202ec") == "a\\x1b[2Jb\\x202ec"


def test_the_local_token_stays_on_this_machine(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AGENTFORGE_TOKEN", raising=False)
    settings.data_dir.mkdir(parents=True)
    (settings.data_dir / "auth-token").write_text("local-test-token", encoding="utf-8")

    assert token_for(settings, "http://127.0.0.1:8000") == "local-test-token"
    assert token_for(settings, "https://agentforge.example.com") == ""


def test_an_unknown_event_is_shown_by_name() -> None:
    assert tasks.describe_event({"type": "new.thing", "data": {}}) == "- new.thing"
