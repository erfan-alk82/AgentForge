"""Authentication for the HTTP API.

Local mode: the backend generates a single per-launch bearer token at startup and
shows it once on the console. The UI retrieves it through :func:`login_status`
without the user copying it by hand (localhost only).

Server mode: an explicit ``AGENTFORGE_AUTH_TOKEN`` is required; :func:`login`
validates the presented bearer token.

All routes except ``/health`` require a valid bearer token. Comparison uses
:func:`hmac.compare_digest` (constant time). Tokens are sent in the
``Authorization: Bearer <token>`` header, never in URLs and never logged.
"""

from __future__ import annotations

import hmac
import secrets
import time
from dataclasses import dataclass, field


def generate_token() -> str:
    """A URL-safe, unpredictable bearer token."""
    return secrets.token_urlsafe(32)


@dataclass
class AuthManager:
    """Holds the current and previous bearer token so rotation does not break clients.

    During the rotation grace window both tokens are accepted.
    """

    mode: str = "off"  # "off" | "local" | "server"
    current: str | None = field(default=None, repr=False)
    previous: str | None = field(default=None, repr=False)
    rotated_at: float | None = None

    def set_tokens(self, current: str, previous: str | None = None) -> None:
        self.previous = previous
        self.current = current
        self.rotated_at = time.time()

    def rotate(self, new_token: str) -> str:
        """Rotate to ``new_token``; the old token stays valid during the grace window."""
        old = self.current
        self.set_tokens(new_token, old)
        return old

    def required(self) -> bool:
        """Whether a bearer token is required on non-health routes."""
        return self.mode in ("local", "server") and self.current is not None

    def verify(self, token: str | None) -> bool:
        """Constant-time comparison against current and (during grace) previous token."""
        if not token or not self.current:
            return False
        if hmac.compare_digest(token, self.current):
            return True
        if self.previous is not None and hmac.compare_digest(token, self.previous):
            return True
        return False
