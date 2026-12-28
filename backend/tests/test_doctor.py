"""`agentforge doctor` (#6): each check, the exit status, and that no secret is printed."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

import agentforge.__main__ as cli
from agentforge import doctor
from agentforge.config import Settings
from agentforge.models import ProviderKind, ProviderRecord, utcnow
from agentforge.storage import open_storage

KEY = "test-only-provider-key"


def _client(status: int) -> httpx.AsyncClient:
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json={"data": []}))
    return httpx.AsyncClient(transport=transport)


def _add_provider(settings: Settings) -> None:
    storage = open_storage(settings)
    try:
        record = ProviderRecord(
            id="example",
            created_at=utcnow(),
            name="Example",
            kind=ProviderKind.OPENAI_COMPATIBLE,
            base_url="https://models.example.com/v1",
            model="example-model",
            api_key=KEY,
        )
        asyncio.run(storage.add_provider(record))
    finally:
        storage.close()


def _run(settings: Settings, status: int) -> list[doctor.Check]:
    async def go() -> list[doctor.Check]:
        async with _client(status) as client:
            return await doctor.run_checks(settings, client=client)

    return asyncio.run(go())


def _named(checks: list[doctor.Check], name: str) -> doctor.Check:
    return next(check for check in checks if check.name == name)


def test_old_python_fails() -> None:
    assert doctor.python_check((3, 10, 0)).state == "fail"


def test_missing_workspace_root_fails(settings: Settings, tmp_path: Path) -> None:
    broken = replace(settings, workspace_roots=(tmp_path / "nowhere",))

    assert doctor.workspace_check(broken).state == "fail"


def test_a_new_setup_is_not_changed(settings: Settings) -> None:
    checks = _run(settings, 200)

    assert _named(checks, "Providers").state == "info"
    assert not settings.db_path.exists()


@pytest.fixture(params=[pytest.param("sqlite", marks=pytest.mark.sqlite_only), "postgres"])
def stored(request: pytest.FixtureRequest, settings: Settings) -> Settings:
    """Settings that name the database the providers are really in, as a server's do.

    The doctor reads the schema version from that database, so the suite-wide switch to
    PostgreSQL, which leaves `database_url` empty, would make it look at a missing file.
    """
    if request.param == "sqlite":
        return settings
    return replace(settings, database_url=request.getfixturevalue("pg_schema_url"))


def test_provider_that_answers_is_ok(stored: Settings) -> None:
    _add_provider(stored)

    check = _named(_run(stored, 200), "Provider Example")

    assert check.state == "ok" and "ms" in check.summary


def test_a_rejected_key_fails_and_is_not_printed(stored: Settings) -> None:
    _add_provider(stored)

    checks = _run(stored, 401)

    assert _named(checks, "Provider Example").state == "fail"
    assert not doctor.passed(checks)
    assert KEY not in json.dumps(doctor.as_json(checks))


def test_json_output_and_exit_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AGENTFORGE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("AGENTFORGE_DATABASE_URL", raising=False)
    monkeypatch.delenv("AGENTFORGE_WORKSPACE_ROOTS", raising=False)

    assert cli.main(["doctor", "--json"]) == 0

    shown = json.loads(capsys.readouterr().out)
    assert shown["ok"] is True
    assert {"Python", "Database", "Rust engine"} <= {check["name"] for check in shown["checks"]}
