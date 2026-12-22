"""Encryption of the secrets kept in the database (#71, ADR 0018).

Values are sealed with AES-256-GCM and bound to the row they belong to, so a sealed value
copied to another row doesn't open. The master key never goes into the database:

1. `AGENTFORGE_SECRET_KEY`, when set (at least 32 characters);
2. else `<data dir>/secret.key`, when it exists;
3. else the OS key store, when the optional `keyring` package is installed;
4. else a new `<data dir>/secret.key`: protected with DPAPI on Windows, mode 0600 elsewhere.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import sys
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from agentforge.errors import AppError

logger = logging.getLogger(__name__)

PREFIX = "enc:v1:"
KEY_FILE = "secret.key"
KEY_ENV = "AGENTFORGE_SECRET_KEY"
MIN_KEY_CHARS = 32
KEY_BYTES = 32
NONCE_BYTES = 12
KEYRING_SERVICE = "agentforge"
KEYRING_NAME = "secret-key"


class SecretKeyError(AppError):
    status_code = 500

    def __init__(self, message: str) -> None:
        super().__init__("secret_key", message)


def is_sealed(value: str) -> bool:
    return value.startswith(PREFIX)


class SecretBox:
    """Seals and opens values. The key is loaded on first use, so none is made until needed."""

    def __init__(self, data_dir: Path, configured: str = "") -> None:
        self._data_dir = data_dir
        self._configured = configured
        self._cipher: AESGCM | None = None

    def seal(self, value: str, context: str) -> str:
        nonce = os.urandom(NONCE_BYTES)
        sealed = self._aes().encrypt(
            nonce, value.encode("utf-8", "surrogatepass"), context.encode()
        )
        return PREFIX + base64.b64encode(nonce + sealed).decode()

    def open(self, value: str, context: str) -> str:
        """The plain value. One saved before encryption is returned as it is."""
        if not is_sealed(value):
            return value
        try:
            raw = base64.b64decode(value[len(PREFIX) :], validate=True)
            plain = self._aes().decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], context.encode())
        except (InvalidTag, ValueError) as exc:
            raise SecretKeyError(
                "A saved secret can't be decrypted: this is not the key it was encrypted with. "
                f"Restore {KEY_FILE} or set {KEY_ENV} to the old value."
            ) from exc
        return plain.decode("utf-8", "surrogatepass")

    def _aes(self) -> AESGCM:
        if self._cipher is None:
            self._cipher = AESGCM(self._load_key())
        return self._cipher

    def _load_key(self) -> bytes:
        configured = self._configured or os.environ.get(KEY_ENV, "").strip()
        if configured:
            if len(configured) < MIN_KEY_CHARS:
                raise SecretKeyError(f"{KEY_ENV} needs at least {MIN_KEY_CHARS} characters.")
            return hashlib.sha256(configured.encode("utf-8", "surrogatepass")).digest()
        path = self._data_dir / KEY_FILE
        if path.is_file():
            return _read_key_file(path)
        stored = _from_keyring()
        if stored is not None:
            return stored
        return _new_key_file(path)


def _from_keyring() -> bytes | None:
    """The key in the OS key store, creating it there; None when there is no usable store."""
    try:
        import keyring
    except ImportError:
        return None
    try:
        value = keyring.get_password(KEYRING_SERVICE, KEYRING_NAME)
        if value is None:
            value = base64.b64encode(os.urandom(KEY_BYTES)).decode()
            keyring.set_password(KEYRING_SERVICE, KEYRING_NAME, value)
        return base64.b64decode(value)
    except Exception:  # a locked or missing store must not stop the server
        logger.warning("The OS key store can't be used; keeping the key in a file instead.")
        return None


def _new_key_file(path: Path) -> bytes:
    key = os.urandom(KEY_BYTES)
    if sys.platform == "win32":
        text = "dpapi:" + base64.b64encode(_dpapi(key, protect=True)).decode()
    else:
        text = "raw:" + base64.b64encode(key).decode()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:  # another process made it first
        return _read_key_file(path)
    with os.fdopen(handle, "w", encoding="ascii") as file:
        file.write(text)
    logger.warning("Made a new encryption key in %s. Back it up apart from the database.", path)
    return key


def _read_key_file(path: Path) -> bytes:
    kind, _, body = path.read_text(encoding="ascii").strip().partition(":")
    try:
        data = base64.b64decode(body, validate=True)
        key = _dpapi(data, protect=False) if kind == "dpapi" else data
    except (ValueError, OSError) as exc:
        raise SecretKeyError(f"{path} can't be read by this user on this computer.") from exc
    if kind not in {"dpapi", "raw"} or len(key) != KEY_BYTES:
        raise SecretKeyError(f"{path} is not an AgentForge key file.")
    return key


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    """Windows Data Protection: only the same user on the same computer can undo it."""
    if sys.platform != "win32":
        raise OSError("DPAPI exists on Windows only.")
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    result = Blob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    # The last-but-one argument, 1, forbids any prompt.
    ok = function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        local_free = ctypes.WinDLL("kernel32").LocalFree
        local_free.argtypes = [ctypes.c_void_p]
        local_free(result.data)
