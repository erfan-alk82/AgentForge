"""GitHub connection: token storage and a small REST client for agent tools.

The token is stored locally like model API keys, is never returned to the
browser, and is never placed in prompts, tool output, command arguments or
remote URLs. Git authenticates through environment-scoped config instead.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import ssl
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from agentforge import github_app
from agentforge.errors import AppError
from agentforge.identity import session_user
from agentforge.storage_contract import StorageBackend

SETTING_KEY = "github"
DEFAULT_CONNECTION = "default"


def _setting_key() -> str:
    """Each signed-in user connects their own account; local mode has one."""
    user = session_user()
    return SETTING_KEY if user is None else f"{SETTING_KEY}:{user.user_id}"


DEFAULT_API = "https://api.github.com"
DEFAULT_WEB = "https://github.com"
API_VERSION = "2022-11-28"
REQUEST_TIMEOUT_S = 30.0
MAX_ERROR_CHARS = 300
UNAVAILABLE = "unavailable"  # removed or refused: never fall back to another account
GONE = (
    "This repository's connection was removed or GitHub refuses it. "
    "Choose a connection again under Integrations."
)
_REPO_PATH = re.compile(r"^/repos/([^/]+/[^/?]+)")
REPO_PATTERN = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


MAX_ANSWERS = 500
_answers: dict[str, tuple[str, bytes]] = {}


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
    # Repositories that use another of the person's connections: "owner/name" -> token.
    others: dict[str, str] = field(default_factory=dict)

    def token_for(self, repo: str) -> str:
        return self.others.get(repo.lower(), self.token)

    @property
    def tokens(self) -> tuple[str, ...]:
        """Every secret this client holds, so none of them is ever shown."""
        return tuple(t for t in (self.token, *self.others.values()) if t and t != UNAVAILABLE)

    @property
    def web_host(self) -> str:
        return urlsplit(self.web_url).netloc

    def token_at(self, path: str) -> str:
        """The key for an API path, or "" when its repository's connection is gone."""
        found = _REPO_PATH.match(path)
        token = self.token_for(found[1]) if found else self.token
        return "" if token == UNAVAILABLE else token

    def _headers(self, path: str = "") -> dict[str, str]:
        found = _REPO_PATH.match(path)
        token = self.token_for(found[1]) if found else self.token
        if token == UNAVAILABLE:
            raise GitHubError(GONE, 401)
        return {
            **({"Authorization": f"Bearer {token}"} if token else {}),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        }

    async def request(self, method: str, path: str, **kwargs: Any) -> Any:
        if method != "GET":
            response = await self._send(method, path, **kwargs)
            return response.json() if response.content else None
        # Asked conditionally: an unchanged answer costs nothing of the rate limit.
        found = _REPO_PATH.match(path)
        token = self.token_for(found[1]) if found else self.token
        key = hashlib.sha256(
            f"{token}\0{self.api_base}{path}\0{kwargs.get('params')}".encode()
        ).hexdigest()
        known = _answers.get(key)
        response = await self._send(method, path, etag=known[0] if known else "", **kwargs)
        if response.status_code == 304 and known:
            return json.loads(known[1])
        if tag := response.headers.get("etag"):
            while len(_answers) >= MAX_ANSWERS:
                _answers.pop(next(iter(_answers)))
            _answers[key] = (tag, response.content)
        return response.json() if response.content else None

    async def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """For what the REST API does not say. Same host, same token."""
        base = self.api_base.removesuffix("/v3")  # Enterprise: /api/v3 and /api/graphql
        response = await self._send(
            "POST",
            "/graphql",
            base=base,
            about=f"/repos/{variables.get('owner')}/{variables.get('name')}",
            json={"query": query, "variables": variables},
        )
        found = response.json()
        if found.get("errors"):
            raise GitHubError("GitHub could not answer that query.")
        return dict(found.get("data") or {})

    async def get_with_headers(self, path: str) -> tuple[Any, httpx.Headers]:
        response = await self._send("GET", path)
        return response.json(), response.headers

    async def _send(
        self,
        method: str,
        path: str,
        *,
        base: str | None = None,
        about: str = "",
        etag: str = "",
        **kwargs: Any,
    ) -> httpx.Response:
        headers = self._headers(about or path)
        if etag:
            headers["If-None-Match"] = etag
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
                headers=self._headers(path),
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

    def git_env(self, repo: str | None = None) -> dict[str, str]:
        """Git config for one command about one repository, without exposing the key.

        Only that repository's key is sent, however its name is spelled in the remote. When the
        repository can't be told and several connections exist, no key is sent at all.
        """
        token = self.token_for(repo) if repo else ("" if self.others else self.token)
        if token == UNAVAILABLE:
            raise GitHubError(GONE, 401)
        env = {
            **({"GIT_SSL_CAINFO": self.ca_file} if self.ca_file else {}),
            "GIT_CONFIG_COUNT": "1" if token else "0",
            "GIT_TERMINAL_PROMPT": "0",
        }
        if token:
            basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            env["GIT_CONFIG_KEY_0"] = f"http.{self.web_url}/.extraheader"
            env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: basic {basic}"
        return env

    def scrub(self, text: str) -> str:
        for token in self.tokens:
            text = text.replace(token, "***")
        return text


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
            "token_hint": f"…{stored['token'][-4:]}" if stored.get("token") else None,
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

    async def disconnect(self, name: str = DEFAULT_CONNECTION) -> None:
        """Forget a connection. A GitHub App's short-lived token is revoked too."""
        if name == DEFAULT_CONNECTION:
            stored = await self._storage.get_setting(_setting_key())
            await self._storage.set_setting(_setting_key(), None)
        else:
            # Which repository chose it stays: they get no key until someone chooses again,
            # never the default account's.
            more = await self.more()
            stored = more["connections"].pop(name, None)
            await self._save(more)
        if stored and stored.get("kind") == "app":
            await github_app.revoke(self._http, self._api_base, stored)
            if not await self._app_in_use():
                await self._forget_app_key()

    async def _app_in_use(self) -> bool:
        default = await self._storage.get_setting(_setting_key()) or {}
        connections = [default, *(await self.more())["connections"].values()]
        return any(c.get("kind") == "app" for c in connections)

    async def _forget_app_key(self) -> None:
        for kind in ("app", "app_state"):
            await self._storage.set_setting(f"{_setting_key()}:{kind}", None)

    async def forget_app(self) -> None:
        """Remove every connection through the app, and its private key."""
        default = await self._storage.get_setting(_setting_key()) or {}
        if default.get("kind") == "app":
            await self.disconnect()
        for name, connection in (await self.more())["connections"].items():
            if connection.get("kind") == "app":
                await self.disconnect(name)
        await self._forget_app_key()

    async def client(self) -> GitHubClient | None:
        stored = await self._storage.get_setting(_setting_key())
        if not stored:
            return None
        more = await self.more()
        known = more["connections"]
        others = {
            repo: await self._token(known[name]) if name in known else UNAVAILABLE
            for repo, name in more["repos"].items()
        }
        return self._client(await self._token(stored), others)

    async def _token(self, connection: dict[str, Any]) -> str:
        if connection.get("kind") != "app":
            return str(connection["token"])
        try:
            return await github_app.installation_token(self._http, self._api_base, connection)
        except GitHubError:
            return UNAVAILABLE

    # -- more connections, chosen per repository -----------------------------

    async def more(self) -> dict[str, Any]:
        stored = await self._storage.get_setting(f"{_setting_key()}:connections")
        return {"connections": {}, "repos": {}, **(stored or {})}

    async def _save(self, more: dict[str, Any]) -> None:
        await self._storage.set_setting(f"{_setting_key()}:connections", more)

    async def connections(self) -> dict[str, Any]:
        """Names, accounts and which repository uses which. Never a key."""
        more = await self.more()
        return {
            "connections": [
                {"name": name, "kind": c.get("kind", "token"), "login": c["login"]}
                for name, c in sorted(more["connections"].items())
            ],
            "repos": more["repos"],
        }

    async def add(self, name: str, connection: dict[str, Any]) -> None:
        """Keep a connection under a name; "default" is the one everything else uses."""
        if name == DEFAULT_CONNECTION:
            await self._storage.set_setting(_setting_key(), connection)
            return
        more = await self.more()
        more["connections"][name] = connection
        await self._save(more)

    async def add_token(self, name: str, token: str) -> None:
        try:
            user = await self._client(token).request("GET", "/user")
        except GitHubError as exc:
            raise AppError("github_auth", str(exc)) from exc
        await self.add(name, {"token": token, "login": user["login"]})

    async def use_for(self, repo: str, name: str | None) -> None:
        more = await self.more()
        if name and name != DEFAULT_CONNECTION:
            if name not in more["connections"]:
                raise AppError("unknown_connection", "There is no connection of that name.")
            more["repos"][repo.lower()] = name
        else:
            more["repos"].pop(repo.lower(), None)
        await self._save(more)

    def _client(self, token: str, others: dict[str, str] | None = None) -> GitHubClient:
        return GitHubClient(
            self._http,
            token,
            self._api_base,
            self.web_url,
            self._ca_file,
            others or {},
        )

    @property
    def http(self) -> httpx.AsyncClient:
        return self._http

    @property
    def api_base(self) -> str:
        return self._api_base

    async def aclose(self) -> None:
        if self._own is not None:
            await self._own.aclose()
