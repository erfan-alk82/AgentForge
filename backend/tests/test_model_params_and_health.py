"""Per-agent model settings (#21), provider health, circuit breaking and fallback order (#14)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.models import ModelParams, ProviderKind, ProviderRecord, utcnow
from agentforge.provider_health import (
    FAILURE_THRESHOLD,
    OPEN_FOR_S,
    HealthTracker,
    MonitoredProvider,
    probe,
)
from agentforge.providers import (
    AssistantTurn,
    Message,
    ProviderError,
    ToolCall,
    build_provider,
)
from agentforge.providers.litellm_adapter import LiteLLMProvider
from agentforge.providers.params import fit
from agentforge.quota import FallbackProvider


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


# -- circuit breaker ---------------------------------------------------------


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


class Scripted:
    def __init__(self, *outcomes: ProviderError | str) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    async def chat(self, messages: Any, tools: Any) -> AssistantTurn:
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, ProviderError):
            raise outcome
        return AssistantTurn(text=outcome)


DOWN = ProviderError("provider_unreachable", "no route", retryable=True)


@pytest.mark.anyio
async def test_circuit_opens_after_repeated_outages_and_closes_after_a_good_trial() -> None:
    clock = Clock()
    tracker = HealthTracker(clock)
    inner = Scripted(*[DOWN] * FAILURE_THRESHOLD, "back")
    provider = MonitoredProvider(inner, _record(), tracker)
    for _ in range(FAILURE_THRESHOLD):
        with pytest.raises(ProviderError, match="no route"):
            await provider.chat([], [])
    assert tracker.get("p1").status == "down" and tracker.get("p1").circuit_open

    with pytest.raises(ProviderError) as refused:
        await provider.chat([], [])
    assert refused.value.code == "provider_circuit_open"
    assert inner.calls == FAILURE_THRESHOLD

    clock.now += OPEN_FOR_S + 1
    assert (await provider.chat([], [])).text == "back"
    assert tracker.get("p1").status == "healthy"


def test_only_one_trial_call_is_let_through() -> None:
    clock = Clock()
    tracker = HealthTracker(clock)
    for _ in range(FAILURE_THRESHOLD):
        tracker.failure("p1", "down")
    clock.now += OPEN_FOR_S + 1
    tracker.acquire(_record())
    with pytest.raises(ProviderError):
        tracker.acquire(_record())
    tracker.release("p1")
    tracker.acquire(_record())


@pytest.mark.anyio
async def test_bad_requests_do_not_count_against_health() -> None:
    tracker = HealthTracker()
    errors = [ProviderError("provider_bad_request", "nope")] * 5
    provider = MonitoredProvider(Scripted(*errors), _record(), tracker)
    for _ in range(5):
        with pytest.raises(ProviderError):
            await provider.chat([], [])
    assert tracker.get("p1").status == "unknown"


@pytest.mark.parametrize(
    ("status", "expected"),
    [(200, "healthy"), (404, "healthy"), (401, "degraded"), (503, "degraded")],
)
@pytest.mark.anyio
async def test_probe(status: int, expected: str) -> None:
    tracker = HealthTracker()
    transport = httpx.MockTransport(lambda _request: httpx.Response(status, json={}))
    async with httpx.AsyncClient(transport=transport) as client:
        await probe(client, _record(), tracker)
    assert tracker.get("p1").status == expected


# -- fallback order ----------------------------------------------------------


def _chain(
    clients: dict[str, Scripted],
    records: dict[str, ProviderRecord],
    order: tuple[str, ...],
    refused: frozenset[str] = frozenset(),
) -> FallbackProvider:
    async def resolve(id_: str) -> ProviderRecord | None:
        return records.get(id_)

    return FallbackProvider(
        records["cloud"],
        lambda record: clients[record.id],
        resolve,
        order=order,
        accept=lambda record: record.id not in refused,
    )


@pytest.mark.anyio
async def test_agent_order_is_tried_before_the_providers_own_fallback() -> None:
    records = {
        "cloud": _record("cloud", fallback="paid"),
        "paid": _record("paid"),
        "local": _record("local"),
    }
    clients = {
        "cloud": Scripted(DOWN),
        "local": Scripted(ProviderError("provider_circuit_open", "paused")),
        "paid": Scripted("from paid"),
    }
    provider = _chain(clients, records, order=("local", "paid"))
    assert (await provider.chat([], [])).text == "from paid"
    assert [clients[n].calls for n in ("cloud", "local", "paid")] == [1, 1, 1]


@pytest.mark.parametrize("code", ["provider_auth", "provider_bad_request", "provider_context"])
@pytest.mark.anyio
async def test_errors_that_are_not_outages_do_not_fall_back(code: str) -> None:
    records = {"cloud": _record("cloud"), "local": _record("local")}
    clients = {"cloud": Scripted(ProviderError(code, "no")), "local": Scripted("local")}
    with pytest.raises(ProviderError, match="no"):
        await _chain(clients, records, order=("local",)).chat([], [])
    assert clients["local"].calls == 0


@pytest.mark.anyio
async def test_a_refused_fallback_is_skipped() -> None:
    records = {"cloud": _record("cloud"), "other": _record("other"), "local": _record("local")}
    clients = {"cloud": Scripted(DOWN), "other": Scripted("leak"), "local": Scripted("safe")}
    provider = _chain(clients, records, ("other", "local"), refused=frozenset({"other"}))
    assert (await provider.chat([], [])).text == "safe"
    assert clients["other"].calls == 0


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
        backup = _add_provider(api, "Backup")
        body = {
            "name": "Careful",
            "role": "executor",
            "params": {"temperature": 0.1, "context_limit": 8000, "truncation": "error"},
            "fallback_provider_ids": [backup],
        }
        created = api.post("/api/v1/agents", json=body)
        assert created.status_code == 201, created.text
        stored = next(a for a in api.get("/api/v1/agents").json() if a["name"] == "Careful")
        assert stored["params"]["temperature"] == 0.1
        assert stored["params"]["truncation"] == "error"
        assert stored["fallback_provider_ids"] == [backup]

        unknown = api.post("/api/v1/agents", json={**body, "fallback_provider_ids": ["nope"]})
        assert unknown.status_code == 404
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


def test_health_api(settings: Settings) -> None:
    with TestClient(create_app(settings, _model([]))) as api:
        provider_id = _add_provider(api)
        [before] = api.get("/api/v1/provider-health").json()
        assert before["provider_id"] == provider_id and before["status"] == "unknown"
        [after] = api.post("/api/v1/provider-health/check").json()
        assert after["status"] == "healthy" and after["checked_at"]
