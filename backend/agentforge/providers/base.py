"""Provider-neutral chat types, error model and shared HTTP retry logic."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

Role = Literal["system", "user", "assistant", "tool"]

MAX_RETRIES = 2
MAX_RETRY_AFTER_S = 10.0
MAX_ERROR_DETAIL_CHARS = 300
RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}
# A 429 that asks to wait longer than this is a used-up quota, not a brief rate limit.
LONG_WAIT_S = 60.0
# Words in a 429 body that mean a quota lasting hours or days (daily caps, no credit).
LASTING_QUOTA_MARKERS = ("insufficient_quota", "perday", "per day", "per_day", "daily")
# Rate-limit headers (OpenAI-compatible, Anthropic) and what they count.
REMAINING_HEADERS = (
    ("x-ratelimit-remaining-requests", "x-ratelimit-reset-requests", "requests"),
    ("x-ratelimit-remaining-tokens", "x-ratelimit-reset-tokens", "tokens"),
    ("anthropic-ratelimit-requests-remaining", "anthropic-ratelimit-requests-reset", "requests"),
    ("anthropic-ratelimit-tokens-remaining", "anthropic-ratelimit-tokens-reset", "tokens"),
    (
        "anthropic-ratelimit-input-tokens-remaining",
        "anthropic-ratelimit-input-tokens-reset",
        "input tokens",
    ),
    (
        "anthropic-ratelimit-output-tokens-remaining",
        "anthropic-ratelimit-output-tokens-reset",
        "output tokens",
    ),
)
RETRY_DELAY = re.compile(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"')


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
        quota: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.retry_after_s = retry_after_s
        # Which quota or limit ran out, when the provider said so (e.g. "requests").
        self.quota = quota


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
    if status == 429:
        return rate_limit_error(response, detail)
    retry_after = response.headers.get("retry-after", "")
    return ProviderError(
        "provider_http_error",
        f"Provider returned HTTP {status}. {detail}".strip(),
        retryable=status in RETRYABLE_STATUS,
        retry_after_s=float(retry_after) if _is_number(retry_after) else None,
    )


def rate_limit_error(response: httpx.Response, detail: str) -> ProviderError:
    """A 429: a brief rate limit (retried) or a used-up quota (not retried; may fall back)."""
    body = response.text[:4000]
    wait = _wait_seconds(response, body)
    quota, reset = _exhausted_limit(response.headers)
    quota = quota or _quota_name(body)
    what = f": {quota}" if quota else ""
    when = f" Resets in {reset}." if reset else ""
    if is_lasting_quota(body) or (wait is not None and wait > LONG_WAIT_S):
        if not when and wait is not None:
            when = f" Resets in about {_duration(wait)}."
        return ProviderError(
            "provider_quota",
            f"Quota used up (429){what}.{when} {detail} Free tiers and their limits can change "
            "at any time; check the provider's plan page.".strip(),
            quota=quota,
            retry_after_s=wait,  # when it returns, if the provider said
        )
    return ProviderError(
        "provider_rate_limited",
        f"Rate limited (429){what}.{when} {detail}".strip(),
        retryable=True,
        retry_after_s=wait,
        quota=quota,
    )


def is_lasting_quota(text: str) -> bool:
    """Whether an error text describes a quota that won't come back within minutes."""
    lowered = text.lower()
    return any(marker in lowered for marker in LASTING_QUOTA_MARKERS)


def _wait_seconds(response: httpx.Response, body: str) -> float | None:
    retry_after = response.headers.get("retry-after", "")
    if _is_number(retry_after):
        return float(retry_after)
    match = RETRY_DELAY.search(body)  # Gemini puts it in the body (RetryInfo).
    return float(match.group(1)) if match else None


def _exhausted_limit(headers: httpx.Headers) -> tuple[str | None, str | None]:
    """The limit whose remaining count is 0, and when it resets, from rate-limit headers."""
    for remaining, reset, label in REMAINING_HEADERS:
        if headers.get(remaining, "").strip() == "0":
            return label, headers.get(reset) or None
    return None, None


def _quota_name(body: str) -> str | None:
    """The quota named in the error body (Gemini quota ids, OpenAI's insufficient_quota)."""
    try:
        data = json.loads(body)
    except ValueError:
        return None
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, dict):
        return None
    if error.get("code") == "insufficient_quota" or error.get("type") == "insufficient_quota":
        return "account credit (insufficient_quota)"
    for item in error.get("details") or []:
        for violation in (item.get("violations") or []) if isinstance(item, dict) else []:
            if isinstance(violation, dict):
                name = violation.get("quotaId") or violation.get("quotaMetric")
                if name:
                    return str(name)[:120]
    return None


def _duration(seconds: float) -> str:
    if seconds < 120:
        return f"{seconds:.0f} s"
    if seconds < 7200:
        return f"{seconds / 60:.0f} min"
    return f"{seconds / 3600:.0f} h"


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
