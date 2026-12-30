"""GitHub connection: token storage and a small REST client for agent tools.

The token is stored locally like model API keys, is never returned to the
browser, and is never placed in prompts, tool output, command arguments or
remote URLs. Git authenticates through environment-scoped config instead.
"""

from __future__ import annotations

import base64
import re
import ssl
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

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
DEFAULT_WEB = "https://github.com"
API_VERSION = "2022-11-28"
REQUEST_TIMEOUT_S = 30.0
MAX_ERROR_CHARS = 300
REPO_PATTERN = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


class GitHubError(Exception):
    """A GitHub failure that is safe to show to the model and the user."""

    def __init__(
        self, message: str, status: int | None = None, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        # Set when GitHub says to stop asking for a while.
        self.retry_after = retry_after


def check_repo(repo: str) -> str:
    if not REPO_PATTERN.match(repo):
        raise GitHubError("Repository must look like 'owner/name'.")
    return repo


@dataclass(frozen=True)
class GitHubClient:
    http: httpx.AsyncClient
    token: str
    api_base: str = DEFAULT_API
    web_url: str = DEFAULT_WEB
    ca_file: str = ""

    @property
    def web_host(self) -> str:
        return urlsplit(self.web_url).netloc

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }

    async def request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = await self._send(method, path, **kwargs)
        return response.json() if response.content else None

    async def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """For what the REST API does not say. Same host, same token."""
        base = self.api_base.removesuffix("/v3")  # Enterprise: /api/v3 and /api/graphql
        response = await self._send(
            "POST", "/graphql", base=base, json={"query": query, "variables": variables}
        )
        found = response.json()
        if found.get("errors"):
            raise GitHubError("GitHub could not answer that query.")
        return dict(found.get("data") or {})

    async def get_with_headers(self, path: str) -> tuple[Any, httpx.Headers]:
        response = await self._send("GET", path)
        return response.json(), response.headers

    async def _send(
        self, method: str, path: str, *, base: str | None = None, **kwargs: Any
    ) -> httpx.Response:
        headers = self._headers()
        try:
            response = await self.http.request(
                method,
                f"{base or self.api_base}{path}",
                headers=headers,
                timeout=REQUEST_TIMEOUT_S,
                **kwargs,
            )
        except httpx.HTTPError as exc:
            raise GitHubError(f"Could not reach GitHub ({type(exc).__name__}).") from exc
        if response.status_code >= 400:
            raise self._failure(response)
        return response

    async def tail(self, path: str, limit: int) -> str:
        """The last `limit` bytes of a text download, such as a job log.

        GitHub redirects these to another host, which the token is not sent to.
        """
        kept = b""
        try:
            async with self.http.stream(
                "GET",
                f"{self.api_base}{path}",
                headers=self._headers(),
                timeout=REQUEST_TIMEOUT_S,
                follow_redirects=True,
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise self._failure(response)
                async for chunk in response.aiter_bytes():
                    kept = (kept + chunk)[-limit:]
        except httpx.HTTPError as exc:
            raise GitHubError(f"Could not reach GitHub ({type(exc).__name__}).") from exc
        return self.scrub(kept.decode("utf-8", errors="replace"))

    def _failure(self, response: httpx.Response) -> GitHubError:
        message = self.scrub(_error_text(response))
        return GitHubError(message, response.status_code, _retry_after(response))

    def git_env(self) -> dict[str, str]:
        """Git config via environment: authenticates HTTPS to GitHub without exposing the token."""
        basic = base64.b64encode(f"x-access-token:{self.token}".encode()).decode()
        return {
            **({"GIT_SSL_CAINFO": self.ca_file} if self.ca_file else {}),
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"http.{self.web_url}/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
            "GIT_TERMINAL_PROMPT": "0",
        }

    def scrub(self, text: str) -> str:
        return text.replace(self.token, "***") if self.token else text


def _retry_after(response: httpx.Response) -> float | None:
    """Seconds to wait when the refusal is about the rate limit."""
    if response.status_code not in (403, 429):
        return None
    try:
        if "retry-after" in response.headers:
            return float(response.headers["retry-after"])
        if response.headers.get("x-ratelimit-remaining") == "0":
            return max(float(response.headers["x-ratelimit-reset"]) - time.time(), 0.0)
    except (KeyError, ValueError):
        return 60.0
    return 60.0 if response.status_code == 429 else None


def _error_text(response: httpx.Response) -> str:
    try:
        message = response.json().get("message", "")
    except ValueError:
        message = ""
    hints = {
        401: "the token is invalid or expired; reconnect GitHub in Integrations",
        403: "the token lacks permission",
        404: "not found or no access",
    }
    hint = hints.get(response.status_code, "")
    text = f"GitHub returned HTTP {response.status_code}" + (f" ({hint})" if hint else "")
    return (f"{text}: {message}" if message else text)[:MAX_ERROR_CHARS]


class GitHubService:
    def __init__(
        self,
        storage: StorageBackend,
        http: httpx.AsyncClient,
        api_base: str = DEFAULT_API,
        web_url: str = "",
        ca_file: str = "",
    ):
        self._storage = storage
        self.web_url = web_url or DEFAULT_WEB
        self._ca_file = ca_file
        # A private authority is trusted for GitHub only, not for model providers.
        self._own = (
            httpx.AsyncClient(verify=ssl.create_default_context(cafile=ca_file))
            if ca_file
            else None
        )
        self._http = self._own or http
        self._api_base = api_base.rstrip("/")

    async def connected(self) -> bool:
        return bool(await self._storage.get_setting(_setting_key()))

    async def status(self) -> dict[str, Any]:
        stored = await self._storage.get_setting(_setting_key())
        if not stored:
            return {"connected": False, "login": None, "token_hint": None, "url": self.web_url}
        return {
            "connected": True,
            "login": stored["login"],
            "token_hint": f"…{stored['token'][-4:]}",
            "url": self.web_url,
        }

    async def connect(self, token: str) -> dict[str, Any]:
        client = self._client(token)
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
        return self._client(stored["token"])

    def _client(self, token: str) -> GitHubClient:
        return GitHubClient(self._http, token, self._api_base, self.web_url, self._ca_file)

    async def aclose(self) -> None:
        if self._own is not None:
            await self._own.aclose()
