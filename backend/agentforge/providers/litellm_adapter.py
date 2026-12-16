"""Optional adapter that sends requests through LiteLLM.

LiteLLM (https://github.com/BerriAI/litellm, MIT) translates OpenAI-format
requests to many providers AgentForge has no native adapter for: Gemini,
Vertex AI, Bedrock, Azure, Cohere, Mistral and more. The model name selects
the service, e.g. ``gemini/gemini-2.0-flash`` or ``bedrock/<model-id>``.

It is not installed by default: ``uv sync --group litellm`` (in ``backend/``).
Requests and responses stay in OpenAI format, so parsing is shared with the
OpenAI-compatible adapter. Keys are passed per request, never through the
environment, and are scrubbed from error messages. LiteLLM's own retries are
off; errors map to AgentForge's error model (auth, billing, rate limits, ...).
"""

from __future__ import annotations

import importlib.util
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from agentforge.models import ModelParams
from agentforge.providers.base import (
    MAX_ERROR_DETAIL_CHARS,
    AssistantTurn,
    Message,
    ProviderError,
    ToolSpec,
    is_lasting_quota,
)
from agentforge.providers.openai_compat import (
    _parse_turn,
    _to_wire,
    _tool_to_wire,
    stream_chunks,
)
from agentforge.providers.streaming import StreamChunk

INSTALL_HINT = "LiteLLM is not installed on the server. In backend/, run: uv sync --group litellm"

Completion = Callable[..., Awaitable[Any]]


def litellm_available() -> bool:
    return importlib.util.find_spec("litellm") is not None


def _load_completion() -> Completion:
    try:
        import litellm  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ProviderError("provider_unavailable", INSTALL_HINT) from exc
    # Quiet, local-first defaults: no telemetry, no debug banners.
    for flag, value in (("telemetry", False), ("suppress_debug_info", True)):
        if hasattr(litellm, flag):
            setattr(litellm, flag, value)
    completion: Completion = litellm.acompletion
    return completion


class LiteLLMProvider:
    def __init__(
        self,
        *,
        model: str,
        api_key: str | None,
        base_url: str,
        timeout_s: float,
        completion: Completion | None = None,
        params: ModelParams | None = None,
    ) -> None:
        self._params = params or ModelParams()
        self._model = model
        self._api_key = api_key
        self._base_url = base_url
        self._timeout_s = timeout_s
        # Injectable for tests; otherwise litellm.acompletion, loaded on first use.
        self._completion = completion

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        kwargs = self._request(messages)
        if tools:
            kwargs["tools"] = [_tool_to_wire(tool) for tool in tools]
            kwargs["tool_choice"] = "auto"
        response = await self._call(kwargs)
        return _parse_turn(_as_dict(response))

    async def stream(self, messages: list[Message]) -> AsyncIterator[StreamChunk]:
        kwargs = self._request(messages)
        kwargs.update(stream=True, stream_options={"include_usage": True})
        response = await self._call(kwargs)
        try:
            async for chunk in response:
                for piece in stream_chunks(_as_dict(chunk)):
                    yield piece
        except ProviderError:
            raise
        except Exception as exc:  # LiteLLM raises its own exception types mid-stream
            raise map_error(exc, secret=self._api_key) from exc

    def _request(self, messages: list[Message]) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": [_to_wire(message) for message in messages],
            "timeout": self._timeout_s,
            "num_retries": 0,
        }
        if self._api_key:
            kwargs["api_key"] = self._api_key
        if self._base_url:
            kwargs["api_base"] = self._base_url
        chosen = {
            "temperature": self._params.temperature,
            "max_tokens": self._params.max_output_tokens,
            "reasoning_effort": self._params.reasoning_effort,
        }
        kwargs.update({key: value for key, value in chosen.items() if value is not None})
        if self._params.reasoning_effort is not None:
            kwargs["drop_params"] = True  # not every model behind LiteLLM has this setting
        return kwargs

    async def _call(self, kwargs: dict[str, Any]) -> Any:
        completion = self._completion or _load_completion()
        try:
            return await completion(**kwargs)
        except ProviderError:
            raise
        except Exception as exc:
            raise map_error(exc, secret=self._api_key) from exc


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    for method in ("model_dump", "to_dict", "dict"):
        dump = getattr(value, method, None)
        if callable(dump):
            result = dump()
            if isinstance(result, dict):
                return result
    raise ProviderError("provider_bad_response", "LiteLLM returned an unexpected response.")


def map_error(exc: Exception, *, secret: str | None = None) -> ProviderError:
    """Translate a LiteLLM exception into AgentForge's error model (safe to show)."""
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    detail = str(getattr(exc, "message", None) or exc)
    if secret:
        detail = detail.replace(secret, "***")
    detail = detail[:MAX_ERROR_DETAIL_CHARS]

    def error(code: str, text: str, *, retryable: bool = False) -> ProviderError:
        return ProviderError(code, f"{text} {detail}".strip(), retryable=retryable)

    if "Timeout" in name or status == 408:
        return ProviderError("provider_timeout", "The provider timed out.", retryable=True)
    if "APIConnectionError" in name or "ServiceUnavailable" in name:
        return error("provider_unreachable", "Could not reach the provider.", retryable=True)
    if status in (401, 403) or "Authentication" in name or "PermissionDenied" in name:
        return error("provider_auth", "Authentication failed.")
    if status == 402:
        return error(
            "provider_billing", "The provider account has no credit or billing is not set up (402)."
        )
    if status == 429 or "RateLimit" in name:
        if is_lasting_quota(detail):
            return error("provider_quota", "Quota used up (429).")
        return error("provider_rate_limited", "Rate limited (429).", retryable=True)
    if "ContextWindowExceeded" in name:
        return error("provider_context", "The conversation is too long for this model.")
    if status == 404 or "NotFound" in name:
        return error("provider_not_found", "Model or endpoint not found.")
    if status == 400 or "BadRequest" in name:
        return error("provider_bad_request", "The provider rejected the request.")
    return error("provider_http_error", f"LiteLLM error ({name}).")
