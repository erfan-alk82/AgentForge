from __future__ import annotations

import pytest

from agentforge.config import Settings


def test_defaults_are_localhost_only(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AGENTFORGE_HOST", "AGENTFORGE_ALLOWED_HOSTS", "AGENTFORGE_ALLOWED_ORIGINS"):
        monkeypatch.delenv(name, raising=False)

    settings = Settings.from_env()

    assert settings.host == "127.0.0.1"
    assert settings.allowed_hosts == ("localhost", "127.0.0.1")


def test_container_settings_come_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTFORGE_HOST", "0.0.0.0")
    monkeypatch.setenv("AGENTFORGE_ALLOWED_HOSTS", "localhost, 127.0.0.1,backend")
    monkeypatch.setenv("AGENTFORGE_ALLOWED_ORIGINS", "http://localhost:8080")
    monkeypatch.setenv("AGENTFORGE_SEARCH_ENGINE", "python")

    settings = Settings.from_env()

    assert settings.host == "0.0.0.0"
    assert settings.allowed_hosts == ("localhost", "127.0.0.1", "backend")
    assert settings.allowed_origins == ("http://localhost:8080",)
    assert settings.search_engine == "python"
