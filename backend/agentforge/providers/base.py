"""Provider-neutral chat types, error model and shared HTTP retry logic."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

Role = Literal["system", "user", "assistant", "tool"]

MAX_RETRIES = 2
MAX_RETRY_AFTER_S = 10.0
MAX_ERROR_DETAIL_CHARS = 300
RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens
        )


def usage_from(body: dict[str, Any], input_key: str, output_key: str) -> Usage:
    """Read token counts from a provider response; missing or odd values count as 0."""
    raw = body.get("usage")
    if not isinstance(raw, dict):
        return Usage()
    return Usage(_token_count(raw, input_key), _token_count(raw, output_key))


def _token_count(raw: dict[str, Any], key: str) -> int:
    value = raw.get(key)
    return value if isinstance(value, int) and value >= 0 else 0


@dataclass(frozen=True)
class AssistantTurn:
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = Usage()


class ProviderError(Exception):
    """A provider failure with a message that is safe to show to the user."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        retry_after_s: float | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.retry_after_s = retry_after_s


class ChatProvider(Protocol):
    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn: ...


async def post_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_s: float,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, Any]:
    """POST JSON with bounded retries on transient failures."""
    last_error: ProviderError | None = None
    for attempt in range(MAX_RETRIES + 1):
        if last_error is not None:
            await sleep(_backoff(attempt, last_error))
        try:
            response = await client.post(url, headers=headers, json=payload, timeout=timeout_s)
        except httpx.TimeoutException:
            last_error = ProviderError(
                "provider_timeout", "The provider timed out.", retryable=True
            )
            continue
        except httpx.HTTPError as exc:
            last_error = ProviderError(
                "provider_unreachable",
                f"Could not reach the provider ({type(exc).__name__}). Check the base URL.",
                retryable=True,
            )
            continue

        if response.status_code < 400:
            try:
                body: dict[str, Any] = response.json()
            except ValueError as exc:
                raise ProviderError(
                    "provider_bad_response", "Provider returned invalid JSON."
                ) from exc
            return body

        last_error = _http_error(response)
        if not last_error.retryable:
            raise last_error

    assert last_error is not None
    raise last_error


def _backoff(attempt: int, error: ProviderError) -> float:
    if error.retry_after_s is not None:
        return min(error.retry_after_s, MAX_RETRY_AFTER_S)
    return float(2 ** (attempt - 1))


def _http_error(response: httpx.Response) -> ProviderError:
    status = response.status_code
    detail = _error_detail(response)
    if status in (401, 403):
        return ProviderError("provider_auth", f"Authentication failed ({status}). {detail}".strip())
    if status == 402:
        return ProviderError(
            "provider_billing",
            f"The provider account has no credit or billing is not set up (402). {detail} "
            "API access is usually prepaid and separate from chat subscriptions.".strip(),
        )
    if status == 404:
        return ProviderError(
            "provider_not_found", f"Endpoint or model not found (404). {detail}".strip()
        )
    retry_after = response.headers.get("retry-after", "")
    return ProviderError(
        "provider_rate_limited" if status == 429 else "provider_http_error",
        f"Provider returned HTTP {status}. {detail}".strip(),
        retryable=status in RETRYABLE_STATUS,
        retry_after_s=float(retry_after) if _is_number(retry_after) else None,
    )


def _is_number(value: str) -> bool:
    return value.replace(".", "", 1).isdigit()


def _error_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    error = body.get("error") if isinstance(body, dict) else None
    message = error.get("message") if isinstance(error, dict) else error
    return str(message)[:MAX_ERROR_DETAIL_CHARS] if message else ""
