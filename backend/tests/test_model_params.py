"""Per-agent model settings (#21)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.models import ModelParams, ProviderKind, ProviderRecord, utcnow
from agentforge.providers import (
    AssistantTurn,
    Message,
    ProviderError,
    ToolCall,
    build_provider,
)
from agentforge.providers.litellm_adapter import LiteLLMProvider
from agentforge.providers.params import fit


def _record(id_: str = "p1", fallback: str | None = None, **fields: Any) -> ProviderRecord:
    return ProviderRecord(
        id=id_,
        name=id_,
        kind=fields.pop("kind", ProviderKind.OPENAI_COMPATIBLE),
        base_url=fields.pop("base_url", "http://model.test/v1"),
        model="m",
        api_key="key",
        created_at=utcnow(),
        fallback_provider_id=fallback,
    )


async def _payload(record: ProviderRecord, params: ModelParams | None) -> dict[str, Any]:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        if record.kind is ProviderKind.ANTHROPIC:
            return httpx.Response(200, json={"content": []})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = build_provider(record, client, timeout_s=5, params=params)
        await provider.chat([Message(role="user", content="hi")], [])
    return seen[0]


# -- parameters on the wire --------------------------------------------------


@pytest.mark.anyio
async def test_unset_parameters_are_not_sent() -> None:
    assert set(await _payload(_record(), ModelParams())) == {"model", "messages"}


@pytest.mark.anyio
async def test_openai_compatible_parameters() -> None:
    params = ModelParams(temperature=0.2, max_output_tokens=300, reasoning_effort="high")
    payload = await _payload(_record(), params)
    assert payload["temperature"] == 0.2
    assert payload["max_tokens"] == 300
    assert payload["reasoning_effort"] == "high"


@pytest.mark.anyio
async def test_official_openai_uses_max_completion_tokens() -> None:
    record = _record(base_url="https://api.openai.com/v1")
    payload = await _payload(record, ModelParams(max_output_tokens=300))
    assert payload["max_completion_tokens"] == 300 and "max_tokens" not in payload


@pytest.mark.anyio
async def test_anthropic_parameters_are_clamped_and_reasoning_effort_is_left_out() -> None:
    record = _record(kind=ProviderKind.ANTHROPIC, base_url="http://anthropic.test")
    params = ModelParams(temperature=1.7, max_output_tokens=900, reasoning_effort="low")
    payload = await _payload(record, params)
    assert payload["temperature"] == 1.0 and payload["max_tokens"] == 900
    assert "reasoning_effort" not in payload


@pytest.mark.anyio
async def test_litellm_parameters() -> None:
    seen: dict[str, Any] = {}

    async def completion(**kwargs: Any) -> Any:
        seen.update(kwargs)
        return {"choices": [{"message": {"content": "ok"}}]}

    provider = LiteLLMProvider(
        model="x/y",
        api_key=None,
        base_url="",
        timeout_s=5,
        completion=completion,
        params=ModelParams(temperature=0, reasoning_effort="medium"),
    )
    await provider.chat([Message(role="user", content="hi")], [])
    assert seen["temperature"] == 0 and seen["reasoning_effort"] == "medium"
    assert seen["drop_params"] is True and "max_tokens" not in seen


# -- context limit -----------------------------------------------------------


def _conversation(rounds: int, output_chars: int) -> list[Message]:
    messages = [Message(role="system", content="rules"), Message(role="user", content="the task")]
    for n in range(rounds):
        call = ToolCall(id=f"c{n}", name="read_file", arguments={"path": f"{n}.txt"})
        messages.append(Message(role="assistant", tool_calls=(call,)))
        messages.append(Message(role="tool", content="x" * output_chars, tool_call_id=f"c{n}"))
    return messages


def test_no_limit_sends_everything() -> None:
    messages = _conversation(5, 10_000)
    assert fit(messages, [], ModelParams()) is messages


def test_drop_oldest_keeps_the_task_and_whole_exchanges() -> None:
    fitted = fit(_conversation(5, 4000), [], ModelParams(context_limit=2500))
    assert [m.content for m in fitted[:2]] == ["rules", "the task"]
    calls = {c.id for m in fitted for c in m.tool_calls}
    results = {m.tool_call_id for m in fitted if m.role == "tool"}
    assert calls == results == {"c3", "c4"}


def test_trim_shortens_old_tool_output_before_dropping_anything() -> None:
    messages = _conversation(3, 4000)
    params = ModelParams(context_limit=1500, truncation="trim_tool_output")
    fitted = fit(messages, [], params)
    assert len(fitted) == len(messages)
    assert "shortened" in fitted[3].content
    assert fitted[-1].content == "x" * 4000
    assert messages[3].content == "x" * 4000  # the agent's own history is untouched


def test_error_strategy_refuses_instead_of_truncating() -> None:
    with pytest.raises(ProviderError, match="context limit"):
        fit(_conversation(5, 4000), [], ModelParams(context_limit=1024, truncation="error"))


def test_a_request_that_cannot_fit_is_refused() -> None:
    with pytest.raises(ProviderError, match="context limit"):
        fit(_conversation(1, 40_000), [], ModelParams(context_limit=1024))


# -- API ---------------------------------------------------------------------


def _model(seen: list[dict[str, Any]]) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "pong"}}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 2},
            },
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _add_provider(api: TestClient, name: str = "Mock") -> str:
    body = {"name": name, "kind": "openai_compatible", "base_url": "http://mock/v1", "model": "m"}
    response = api.post("/api/v1/providers", json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_agent_settings_round_trip(settings: Settings) -> None:
    with TestClient(create_app(settings, _model([]))) as api:
        body = {
            "name": "Careful",
            "role": "executor",
            "params": {"temperature": 0.1, "context_limit": 8000, "truncation": "error"},
        }
        created = api.post("/api/v1/agents", json=body)
        assert created.status_code == 201, created.text
        stored = next(a for a in api.get("/api/v1/agents").json() if a["name"] == "Careful")
        assert stored["params"]["temperature"] == 0.1
        assert stored["params"]["truncation"] == "error"

        hot = api.post("/api/v1/agents", json={**body, "params": {"temperature": 9}})
        assert hot.status_code == 422


def test_try_a_prompt_with_unsaved_settings(settings: Settings) -> None:
    seen: list[dict[str, Any]] = []
    with TestClient(create_app(settings, _model(seen))) as api:
        body = {
            "provider_id": _add_provider(api),
            "prompt": "ping",
            "instructions": "Be brief.",
            "params": {"temperature": 0.3, "max_output_tokens": 50},
        }
        result = api.post("/api/v1/agents/test", json=body).json()
    assert result["ok"] and result["message"] == "pong"
    assert (result["input_tokens"], result["output_tokens"]) == (7, 2)
    assert seen[-1]["temperature"] == 0.3 and seen[-1]["max_tokens"] == 50
    assert seen[-1]["messages"][0] == {"role": "system", "content": "Be brief."}
