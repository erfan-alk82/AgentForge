"""Secrets in the database are encrypted (#71)."""

from __future__ import annotations

import sqlite3
import sys
import uuid
from contextlib import closing
from pathlib import Path

import pytest

from agentforge.models import McpServerRecord, ProviderKind, ProviderRecord, utcnow
from agentforge.secretbox import KEY_ENV, KEY_FILE, SecretBox, SecretKeyError
from agentforge.storage import Storage

KEY = "sk-very-secret-api-key"
TOKEN = "ghp_very-secret-token"
ENV_VALUE = "very-secret-env-value"


def _provider(api_key: str | None = KEY) -> ProviderRecord:
    return ProviderRecord(
        id=uuid.uuid4().hex,
        name="p",
        kind=ProviderKind.OPENAI_COMPATIBLE,
        base_url="http://localhost",
        model="m",
        api_key=api_key,
        created_at=utcnow(),
    )


async def _fill(storage: Storage) -> tuple[str, str]:
    provider = await storage.add_provider(_provider())
    server = McpServerRecord(
        id="s1",
        name="server",
        command="x",
        args=[],
        env={"TOKEN": ENV_VALUE},
        enabled=True,
        tools=[],
        last_error=None,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    await storage.save_mcp_server(server)
    await storage.set_setting("github", {"token": TOKEN, "login": "ada"})
    return provider.id, server.id


def _on_disk(folder: Path) -> bytes:
    return b"".join(path.read_bytes() for path in folder.glob("a.db*"))


@pytest.mark.sqlite_only
@pytest.mark.anyio
async def test_secrets_are_readable_in_the_app_and_not_in_the_file(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "a.db")
    try:
        provider_id, server_id = await _fill(storage)
        provider = await storage.get_provider(provider_id)
        server = await storage.get_mcp_server(server_id)
        github = await storage.get_setting("github")
    finally:
        storage.close()

    assert provider is not None and provider.api_key == KEY
    assert server is not None and server.env == {"TOKEN": ENV_VALUE}
    assert github == {"token": TOKEN, "login": "ada"}
    for secret in (KEY, TOKEN, ENV_VALUE):
        assert secret.encode() not in _on_disk(tmp_path)


@pytest.mark.sqlite_only
@pytest.mark.anyio
async def test_plain_text_from_before_is_encrypted_once(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "a.db")
    try:
        provider = await storage.add_provider(_provider())
        with closing(sqlite3.connect(tmp_path / "a.db")) as conn, conn:
            conn.execute("UPDATE providers SET api_key=?", (KEY,))
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES (?, ?)",
                ("github", f'{{"token": "{TOKEN}", "login": "a"}}'),
            )

        assert await storage.encrypt_secrets() == 2
        assert await storage.encrypt_secrets() == 0
        read = await storage.get_provider(provider.id)
        github = await storage.get_setting("github")
    finally:
        storage.close()

    assert read is not None and read.api_key == KEY and github["token"] == TOKEN
    assert KEY.encode() not in _on_disk(tmp_path) and TOKEN.encode() not in _on_disk(tmp_path)


def test_a_sealed_value_opens_only_where_it_was_saved(tmp_path: Path) -> None:
    box = SecretBox(tmp_path)
    sealed = box.seal(KEY, "providers:1")

    assert box.open(sealed, "providers:1") == KEY
    assert sealed != box.seal(KEY, "providers:1")
    with pytest.raises(SecretKeyError):
        box.open(sealed, "providers:2")
    with pytest.raises(SecretKeyError):
        SecretBox(tmp_path, "another-key-of-enough-length-here!").open(sealed, "providers:1")


def test_the_key_file_is_made_once_and_kept_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(KEY_ENV)
    monkeypatch.setitem(sys.modules, "keyring", None)  # as if it were not installed
    box = SecretBox(tmp_path)
    assert not (tmp_path / KEY_FILE).exists()

    sealed = box.seal(KEY, "c")

    assert SecretBox(tmp_path).open(sealed, "c") == KEY
    if sys.platform == "win32":
        assert (tmp_path / KEY_FILE).read_text().startswith("dpapi:")
    else:
        assert (tmp_path / KEY_FILE).stat().st_mode & 0o077 == 0


def test_a_short_configured_key_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SecretKeyError, match="at least"):
        SecretBox(tmp_path, "short").seal(KEY, "c")
