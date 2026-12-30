"""A GitHub App of this installation, made through GitHub's manifest flow (ADR 0056).

The app's private key signs a short request for a token of one installation; the token
lives an hour. The key is stored sealed like other credentials and never leaves the server.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from agentforge.errors import AppError, ConflictError

PERMISSIONS = {
    "contents": "write",
    "issues": "write",
    "pull_requests": "write",
    "checks": "read",
    "statuses": "read",
    "actions": "read",
    "metadata": "read",
}
# Installation tokens by (API address, app, installation): token and when it ends.
_tokens: dict[tuple[str, str, str], tuple[str, float]] = {}


def manifest(web_url: str, origin: str, name: str, organization: str) -> dict[str, Any]:
    """What the browser posts to GitHub to create the app, and the state to expect back."""
    parts = urlsplit(origin)
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query:
        raise AppError("invalid_origin", "That is not the address of this AgentForge.")
    home = f"{parts.scheme}://{parts.netloc}"
    state = secrets.token_urlsafe(24)
    owner = f"/organizations/{quote(organization, safe='')}" if organization else ""
    body = {
        "name": name,
        "url": home,
        "redirect_url": f"{home}/?github_app=1",
        "public": False,
        "default_permissions": PERMISSIONS,
        "default_events": [],
    }
    action = f"{web_url}{owner}/settings/apps/new?state={state}"
    return {"action": action, "manifest": json.dumps(body), "state": state}


async def convert(http: httpx.AsyncClient, api: str, code: str) -> dict[str, Any]:
    """Exchange GitHub's one-time code for the new app's id and key."""
    found = await _call(http, "POST", f"{api}/app-manifests/{quote(code, safe='')}/conversions")
    return {"app_id": str(found["id"]), "slug": found["slug"], "pem": found["pem"]}


def jwt(app: dict[str, Any]) -> str:
    key = serialization.load_pem_private_key(app["pem"].encode(), password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ConflictError("app_key", "The app's key is not an RSA key.")
    now = int(time.time())
    claims = {"iat": now - 60, "exp": now + 540, "iss": str(app["app_id"])}
    signed = ".".join(
        _b64(json.dumps(part).encode()) for part in ({"alg": "RS256", "typ": "JWT"}, claims)
    )
    signature = key.sign(signed.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signed}.{_b64(signature)}"


async def installations(
    http: httpx.AsyncClient, api: str, app: dict[str, Any]
) -> list[dict[str, Any]]:
    found = await _call(http, "GET", f"{api}/app/installations?per_page=100", jwt(app))
    return [{"id": i["id"], "account": i["account"]["login"]} for i in found]


async def installation_token(http: httpx.AsyncClient, api: str, connection: dict[str, Any]) -> str:
    key = (api, str(connection["app_id"]), str(connection["installation_id"]))
    token, ends = _tokens.get(key, ("", 0.0))
    if ends - time.time() > 120:
        return token
    url = f"{api}/app/installations/{connection['installation_id']}/access_tokens"
    found = await _call(http, "POST", url, jwt(connection))
    ends = datetime.fromisoformat(found["expires_at"].replace("Z", "+00:00")).timestamp()
    _tokens[key] = (found["token"], ends)
    return str(found["token"])


async def revoke(http: httpx.AsyncClient, api: str, connection: dict[str, Any]) -> None:
    key = (api, str(connection["app_id"]), str(connection["installation_id"]))
    token, _ = _tokens.pop(key, ("", 0.0))
    if not token:
        return  # nothing is out there but what expires within the hour
    try:
        await http.delete(f"{api}/installation/token", headers=_headers(token), timeout=30)
    except httpx.HTTPError:
        pass  # it expires on its own


def _headers(token: str) -> dict[str, str]:
    base = {"Accept": "application/vnd.github+json"}
    return {**base, "Authorization": f"Bearer {token}"} if token else base


async def _call(http: httpx.AsyncClient, method: str, url: str, token: str = "") -> Any:
    from agentforge.github_service import GitHubError  # it imports this module

    try:
        response = await http.request(method, url, headers=_headers(token), timeout=30)
    except httpx.HTTPError as exc:
        raise GitHubError(f"Could not reach GitHub ({type(exc).__name__}).") from exc
    if response.status_code >= 400:
        raise GitHubError(
            f"GitHub refused the app (HTTP {response.status_code}). Connect again in Integrations.",
            response.status_code,
        )
    return response.json()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()
