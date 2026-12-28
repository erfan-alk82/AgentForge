"""Reaching the API: a running server, or one started for this command with `--local`."""

from __future__ import annotations

import contextlib
import getpass
import os
import secrets
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

import httpx

from agentforge.auth import TOKEN_FILE
from agentforge.config import Settings
from agentforge.runner_client import LOOPBACK, check_server

PROJECT_HEADER = "X-AgentForge-Project"
TIMEOUT_S = 130.0
CONNECT_TIMEOUT_S = 10.0
START_TIMEOUT_S = 30.0


class CliError(RuntimeError):
    """A failure to show as one line."""


class Api:
    """The HTTP API with its error envelope turned into `CliError`."""

    def __init__(self, http: httpx.Client) -> None:
        self.http = http

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise CliError(
                f"Could not reach the server ({type(exc).__name__}). Start it with "
                "`agentforge serve`, or add --local."
            ) from exc
        if response.status_code >= 400:
            raise CliError(error_message(response))
        return response.json() if response.content else None

    def get(self, path: str, **kwargs: Any) -> Any:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> Any:
        return self.request("POST", path, **kwargs)


def error_message(response: httpx.Response) -> str:
    try:
        error = response.json()["error"]
        return f"{error['message']} ({error['code']})"
    except (ValueError, KeyError, TypeError):
        return f"The server answered HTTP {response.status_code}."


def server_url(settings: Settings, given: str) -> str:
    return given or os.environ.get("AGENTFORGE_SERVER", "") or f"http://127.0.0.1:{settings.port}"


def token_for(settings: Settings, url: str) -> str:
    """AGENTFORGE_TOKEN, else this machine's local token, which is never sent elsewhere."""
    token = os.environ.get("AGENTFORGE_TOKEN", "").strip()
    if token:
        return token
    if urlsplit(url).hostname not in LOOPBACK:
        return ""
    if settings.auth_token:
        return settings.auth_token
    file = settings.data_dir / TOKEN_FILE
    return file.read_text(encoding="utf-8").strip() if file.is_file() else ""


def _sign_in(http: httpx.Client, user: str) -> None:
    password = getpass.getpass(f"Password for {user}: ")
    login = Api(http).post("/api/v1/auth/login", json={"name": user, "password": password})
    http.headers["Authorization"] = f"Bearer {login['token']}"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _answers(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=2.0, trust_env=False).status_code == 200
    except httpx.HTTPError:
        return False


@contextlib.contextmanager
def _local_server(settings: Settings) -> Iterator[tuple[str, str]]:
    """Run the API in this process for one command. Yields its address and token."""
    import uvicorn

    from agentforge.app import create_app

    if settings.auth_mode == "users":
        raise CliError("--local is not available with AGENTFORGE_AUTH=users. Use a server.")
    default = f"http://127.0.0.1:{settings.port}"
    if _answers(default):
        # A second server on one database would mark the first one's tasks as interrupted.
        raise CliError(f"A server is already running at {default}. Leave out --local.")
    token = secrets.token_urlsafe(32)
    port = _free_port()
    local = replace(settings, auth_mode="local", auth_token=token, host="127.0.0.1", port=port)
    server = uvicorn.Server(
        uvicorn.Config(create_app(local), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + START_TIMEOUT_S
    try:
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                raise CliError("The local server did not start. Run `agentforge doctor`.")
            time.sleep(0.05)
        yield url, token
    finally:
        server.should_exit = True
        thread.join(timeout=START_TIMEOUT_S)


@contextlib.contextmanager
def connect(
    settings: Settings,
    *,
    server: str = "",
    local: bool = False,
    insecure: bool = False,
    project: str = "",
    user: str = "",
) -> Iterator[Api]:
    context = (
        _local_server(settings)
        if local
        else contextlib.nullcontext((server_url(settings, server), ""))
    )
    with context as (url, token):
        url = check_server(url, insecure=insecure)
        headers = {PROJECT_HEADER: project} if project else {}
        token = token or ("" if user else token_for(settings, url))
        if token:
            headers["Authorization"] = f"Bearer {token}"
        loopback = urlsplit(url).hostname in LOOPBACK
        with httpx.Client(
            base_url=url,
            headers=headers,
            timeout=httpx.Timeout(TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
            trust_env=not loopback,
        ) as http:
            if user:
                _sign_in(http, user)
            yield Api(http)
