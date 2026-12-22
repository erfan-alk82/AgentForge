"""API authentication (#69, ADR 0016).

Three modes, chosen by AGENTFORGE_AUTH:

- `local` (default): one token per launch, written to `<data dir>/auth-token` for the process
  that serves the UI to attach. Nobody copies it by hand and the browser never sees it.
- `users`: people sign in with a name and password and get a session cookie. A runner or a
  script sends the same session token as `Authorization: Bearer`.
- `off`: no check. Only accepted when the API listens on this machine alone.

Tokens are compared in constant time, stored only as hashes, never put in URLs and never logged.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import timedelta
from pathlib import Path

from agentforge.config import Settings
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.identity import LOCAL_PRINCIPAL, Principal
from agentforge.models import SessionRecord, UserRecord, utcnow
from agentforge.storage_contract import StorageBackend

logger = logging.getLogger(__name__)

AUTH_MODES = ("local", "users", "off")
SESSION_COOKIE = "agentforge_session"
TOKEN_FILE = "auth-token"
# Written for the Docker images: the token for the dev server, and an nginx include.
SHARED_TOKEN_FILE = "token"
SNIPPET_FILE = "auth.conf"
TOKEN_BYTES = 32
MIN_PASSWORD_CHARS = 10
MAX_PASSWORD_CHARS = 200
MAX_FAILURES = 5
FAILURE_WINDOW_S = 300.0
LOOPBACK = ("127.0.0.1", "localhost", "::1")
# scrypt cost: about 50 ms and 32 MB per check.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, salt, digest = stored.split("$")
        expected = bytes.fromhex(digest)
        actual = _scrypt(password, bytes.fromhex(salt))
    except ValueError:
        return False
    return kind == "scrypt" and hmac.compare_digest(actual, expected)


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8", "surrogatepass"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        maxmem=64 * 1024 * 1024,
        dklen=32,
    )


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def check_mode(settings: Settings) -> None:
    """Fail before serving when the mode is unknown or unsafe for where the API listens."""
    if settings.auth_mode not in AUTH_MODES:
        raise ValueError(f"AGENTFORGE_AUTH must be one of {', '.join(AUTH_MODES)}.")
    if settings.auth_mode == "off" and settings.host not in LOOPBACK:
        raise ValueError(
            "AGENTFORGE_AUTH=off is only allowed when AGENTFORGE_HOST is this machine "
            "(127.0.0.1). Use `local` or `users`."
        )


def write_private(path: Path, text: str, mode: int = 0o600) -> None:
    """Write a secret so that it is never readable by others, even for a moment."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.write(text)


class AuthService:
    def __init__(self, storage: StorageBackend, settings: Settings) -> None:
        self._storage = storage
        self._settings = settings
        self._local_token = ""
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    @property
    def mode(self) -> str:
        return self._settings.auth_mode

    async def startup(self) -> None:
        check_mode(self._settings)
        await asyncio.to_thread(self._publish_local_token)
        if self.mode == "users":
            await self._storage.delete_expired_sessions(utcnow())
            if not await self._storage.list_users():
                logger.warning("No users yet. Create one with: agentforge users add NAME --admin")

    def rotate_local_token(self) -> None:
        """Replace the local token; whoever serves the UI reads the new one from the file."""
        self._local_token = ""
        self._publish_local_token(fresh=True)

    def _publish_local_token(self, *, fresh: bool = False) -> None:
        file = self._settings.data_dir / TOKEN_FILE
        shared = self._settings.auth_shared_dir
        if self.mode != "local":
            # A token from an earlier local run must not be attached by a proxy any more.
            file.unlink(missing_ok=True)
            if shared:
                for name in (SHARED_TOKEN_FILE, SNIPPET_FILE):
                    (Path(shared) / name).unlink(missing_ok=True)
            return
        token = self._settings.auth_token
        if not token and shared and not fresh:
            # nginx reads the token once, so a container restart must keep it.
            existing = Path(shared) / SHARED_TOKEN_FILE
            if existing.is_file():
                token = existing.read_text(encoding="utf-8").strip()
        self._local_token = token or secrets.token_urlsafe(TOKEN_BYTES)
        write_private(file, self._local_token)
        if shared:
            # The volume is mounted only into the two containers; nginx runs as another user.
            write_private(Path(shared) / SHARED_TOKEN_FILE, self._local_token, 0o644)
            snippet = f'proxy_set_header Authorization "Bearer {self._local_token}";\n'
            write_private(Path(shared) / SNIPPET_FILE, snippet, 0o644)

    async def authenticate(self, bearer: str, cookie: str) -> Principal | None:
        """The caller, from the Authorization header's token or the session cookie."""
        if self.mode == "off":
            return LOCAL_PRINCIPAL
        if self.mode == "local":
            ok = bool(self._local_token) and hmac.compare_digest(
                bearer.encode("utf-8", "surrogatepass"), self._local_token.encode()
            )
            return LOCAL_PRINCIPAL if ok else None
        token = bearer or cookie
        if not token:
            return None
        session = await self._storage.get_session(token_hash(token))
        if session is None or session.expires_at <= utcnow():
            return None
        user = await self._storage.get_user(session.user_id)
        if user is None or user.disabled:
            return None
        return Principal(user.id, user.name, is_admin=user.is_admin)

    # -- sign-in ---------------------------------------------------------------

    async def login(self, name: str, password: str) -> tuple[str, Principal]:
        self._require_users_mode()
        key = name.casefold()
        self._check_throttle(key)
        user = await self._storage.get_user_by_name(name)
        # Check a password even for an unknown name, so both take as long.
        stored = user.password_hash if user else _DUMMY_HASH
        matches = await asyncio.to_thread(verify_password, password, stored)
        if user is None or user.disabled or not matches:
            self._failures[key].append(time.monotonic())
            raise AppError("login_failed", "Wrong name or password.", status_code=401)
        self._failures.pop(key, None)
        token = await self.new_session(user.id)
        return token, Principal(user.id, user.name, is_admin=user.is_admin)

    async def new_session(self, user_id: str) -> str:
        token = secrets.token_urlsafe(TOKEN_BYTES)
        now = utcnow()
        await self._storage.add_session(
            SessionRecord(
                token_hash=token_hash(token),
                user_id=user_id,
                created_at=now,
                expires_at=now + timedelta(hours=self._settings.session_hours),
            )
        )
        return token

    async def logout(self, token: str) -> None:
        if token:
            await self._storage.delete_session(token_hash(token))

    def _check_throttle(self, key: str) -> None:
        recent = self._failures[key]
        while recent and time.monotonic() - recent[0] > FAILURE_WINDOW_S:
            recent.popleft()
        if len(recent) >= MAX_FAILURES:
            raise AppError(
                "login_throttled",
                "Too many failed sign-ins. Wait a few minutes and try again.",
                status_code=429,
            )

    def _require_users_mode(self) -> None:
        if self.mode != "users":
            raise ConflictError("auth_local", "This server has no user sign-in (local mode).")

    # -- users -------------------------------------------------------------------

    async def list_users(self) -> list[UserRecord]:
        return await self._storage.list_users()

    async def create_user(self, name: str, password: str, *, is_admin: bool = False) -> UserRecord:
        name = name.strip()
        if not name or len(name) > 80:
            raise AppError("invalid_name", "A user name has 1 to 80 characters.")
        _check_password(password)
        if await self._storage.get_user_by_name(name):
            raise ConflictError("user_exists", f"There is already a user called {name}.")
        user = UserRecord(
            id=uuid.uuid4().hex,
            name=name,
            password_hash=await asyncio.to_thread(hash_password, password),
            is_admin=is_admin,
            created_at=utcnow(),
        )
        await self._storage.save_user(user)
        return user

    async def set_password(self, user_id: str, password: str) -> None:
        """Change a password and end every session of that user."""
        user = await self._require_user(user_id)
        _check_password(password)
        hashed = await asyncio.to_thread(hash_password, password)
        await self._storage.save_user(user.model_copy(update={"password_hash": hashed}))
        await self._storage.delete_user_sessions(user_id)

    async def change_password(self, user_id: str, current: str, new: str) -> None:
        user = await self._require_user(user_id)
        self._check_throttle(user.name.casefold())
        if not await asyncio.to_thread(verify_password, current, user.password_hash):
            self._failures[user.name.casefold()].append(time.monotonic())
            raise AppError("login_failed", "The current password is wrong.", status_code=403)
        await self.set_password(user_id, new)

    async def set_disabled(self, user_id: str, disabled: bool) -> None:
        user = await self._require_user(user_id)
        await self._storage.save_user(user.model_copy(update={"disabled": disabled}))
        if disabled:
            await self._storage.delete_user_sessions(user_id)

    async def _require_user(self, user_id: str) -> UserRecord:
        user = await self._storage.get_user(user_id)
        if user is None:
            raise NotFoundError("user_not_found", "User not found.")
        return user


def _check_password(password: str) -> None:
    if not MIN_PASSWORD_CHARS <= len(password) <= MAX_PASSWORD_CHARS:
        raise AppError(
            "weak_password",
            f"A password has {MIN_PASSWORD_CHARS} to {MAX_PASSWORD_CHARS} characters.",
        )


# Matches nothing; only spends the same time as a real check.
_DUMMY_HASH = f"scrypt${'00' * 16}${'00' * 32}"
