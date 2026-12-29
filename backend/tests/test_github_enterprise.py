"""A GitHub server on another host (#203)."""

from __future__ import annotations

import httpx
import pytest

from agentforge.config import Settings
from agentforge.github_service import GitHubClient, GitHubError
from agentforge.repos import remote_repo

SERVER = "https://git.example.com:8443"


def test_one_address_sets_api_git_and_links(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTFORGE_GITHUB_API", raising=False)
    monkeypatch.delenv("AGENTFORGE_GITHUB_URL", raising=False)
    assert Settings.from_env().github_api == "https://api.github.com"
    monkeypatch.setenv("AGENTFORGE_GITHUB_URL", "http://git.example.com")
    with pytest.raises(ValueError, match="https"):
        Settings.from_env()
    monkeypatch.setenv("AGENTFORGE_GITHUB_URL", f"{SERVER}/")
    settings = Settings.from_env()
    assert settings.github_url == SERVER and settings.github_api == f"{SERVER}/api/v3"

    client = GitHubClient(httpx.AsyncClient(), "secret", settings.github_api, SERVER, "ca.pem")
    env = client.git_env()

    assert env["GIT_CONFIG_KEY_0"] == f"http.{SERVER}/.extraheader"
    assert env["GIT_SSL_CAINFO"] == "ca.pem" and "secret" not in str(env)
    assert remote_repo(f"{SERVER}/team/app.git", client.web_host) == "team/app"
    assert remote_repo("https://github.com/team/app.git", client.web_host) is None


@pytest.mark.anyio
async def test_requests_go_to_that_server_and_an_expired_token_says_what_to_do() -> None:
    seen: list[str] = []

    def server(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(401, json={"message": "Bad credentials"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(server)) as http:
        client = GitHubClient(http, "secret", f"{SERVER}/api/v3", SERVER)
        with pytest.raises(GitHubError, match="reconnect GitHub") as refused:
            await client.request("GET", "/user")

    assert seen == [f"{SERVER}/api/v3/user"] and "secret" not in str(refused.value)
