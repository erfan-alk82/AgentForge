"""GitHub connection: token storage and a small REST client for agent tools.

The token is stored locally like model API keys, is never returned to the
browser, and is never placed in prompts, tool output, command arguments or
remote URLs. Git authenticates through environment-scoped config instead.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import Any

import httpx

from agentforge.errors import AppError
from agentforge.identity import session_user
from agentforge.storage_contract import StorageBackend

SETTING_KEY = "github"


def _setting_key() -> str:
    """Each signed-in user connects their own account; local mode has one."""
    user = session_user()
    return SETTING_KEY if user is None else f"{SETTING_KEY}:{user.user_id}"


DEFAULT_API = "https://api.github.com"
API_VERSION = "2022-11-28"
REQUEST_TIMEOUT_S = 30.0
MAX_ERROR_CHARS = 300
REPO_PATTERN = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


class GitHubError(Exception):
    """A GitHub failure that is safe to show to the model and the user."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def check_repo(repo: str) -> str:
    if not REPO_PATTERN.match(repo):
        raise GitHubError("Repository must look like 'owner/name'.")
    return repo


@dataclass(frozen=True)
class GitHubClient:
    http: httpx.AsyncClient
    token: str
    api_base: str = DEFAULT_API
    web_host: str = "github.com"

    async def request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }
        try:
            response = await self.http.request(
                method,
                f"{self.api_base}{path}",
                headers=headers,
                timeout=REQUEST_TIMEOUT_S,
                **kwargs,
            )
        except httpx.HTTPError as exc:
            raise GitHubError(f"Could not reach GitHub ({type(exc).__name__}).") from exc
        if response.status_code >= 400:
            raise GitHubError(self.scrub(_error_text(response)), response.status_code)
        return response.json() if response.content else None

    def git_env(self) -> dict[str, str]:
        """Git config via environment: authenticates HTTPS to GitHub without exposing the token."""
        basic = base64.b64encode(f"x-access-token:{self.token}".encode()).decode()
        return {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"http.https://{self.web_host}/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
            "GIT_TERMINAL_PROMPT": "0",
        }

    def scrub(self, text: str) -> str:
        return text.replace(self.token, "***") if self.token else text


def _error_text(response: httpx.Response) -> str:
    try:
        message = response.json().get("message", "")
    except ValueError:
        message = ""
    hints = {
        401: "the token is invalid or expired",
        403: "the token lacks permission",
        404: "not found or no access",
    }
    hint = hints.get(response.status_code, "")
    text = f"GitHub returned HTTP {response.status_code}" + (f" ({hint})" if hint else "")
    return (f"{text}: {message}" if message else text)[:MAX_ERROR_CHARS]


class GitHubService:
    def __init__(
        self, storage: StorageBackend, http: httpx.AsyncClient, api_base: str = DEFAULT_API
    ):
        self._storage = storage
        self._http = http
        self._api_base = api_base.rstrip("/")

    async def status(self) -> dict[str, Any]:
        stored = await self._storage.get_setting(_setting_key())
        if not stored:
            return {"connected": False, "login": None, "token_hint": None}
        return {
            "connected": True,
            "login": stored["login"],
            "token_hint": f"…{stored['token'][-4:]}",
        }

    async def connect(self, token: str) -> dict[str, Any]:
        client = GitHubClient(self._http, token, self._api_base)
        try:
            user = await client.request("GET", "/user")
        except GitHubError as exc:
            raise AppError("github_auth", str(exc)) from exc
        await self._storage.set_setting(_setting_key(), {"token": token, "login": user["login"]})
        return await self.status()

    async def disconnect(self) -> None:
        await self._storage.set_setting(_setting_key(), None)

    async def client(self) -> GitHubClient | None:
        stored = await self._storage.get_setting(_setting_key())
        if not stored:
            return None
        return GitHubClient(self._http, stored["token"], self._api_base)
