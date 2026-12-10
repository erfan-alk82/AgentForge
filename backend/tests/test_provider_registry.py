"""Provider registry: presets, known models and resolved capabilities."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agentforge.models import ModelCapabilities, ProviderKind
from agentforge.provider_registry import parse_registry, registry

OPENAI = ProviderKind.OPENAI_COMPATIBLE


def test_bundled_registry_is_consistent() -> None:
    data = registry()
    keys = [p.key for p in data.presets]
    assert len(keys) == len(set(keys)) and "custom" in keys
    assert len({m.id for m in data.models}) == len(data.models)
    for preset in data.presets:
        if preset.default_model and data.model(preset.default_model):
            assert data.model(preset.default_model) is not None


def test_vendor_api_gets_registry_capabilities_and_dated_prices() -> None:
    resolved = registry().resolve(
        ProviderKind.ANTHROPIC, "https://api.anthropic.com", "claude-sonnet-5-5"
    )
    caps = resolved.capabilities
    assert (caps.tool_calling, caps.vision, caps.context_window) == (True, True, 1_000_000)
    assert (caps.input_price, caps.output_price) == (2.0, 10.0)
    assert resolved.prices_as_of and resolved.preset == "anthropic" and not resolved.local
    assert resolved.estimate_cost(1_000_000, 100_000) == pytest.approx(3.0)


def test_another_host_keeps_capabilities_but_not_vendor_prices() -> None:
    resolved = registry().resolve(OPENAI, "https://openrouter.ai/api/v1", "openai/gpt-4.1-mini")
    assert resolved.capabilities.tool_calling is True
    assert resolved.capabilities.input_price is None, "OpenRouter sets its own prices"
    assert resolved.estimate_cost(10, 10) is None
    proxy = registry().resolve(OPENAI, "https://llm.internal.example/v1", "gpt-4.1-mini")
    assert proxy.preset is None and proxy.capabilities.input_price is None


def test_local_servers_are_free_and_unknown_models_stay_unknown() -> None:
    resolved = registry().resolve(OPENAI, "http://localhost:11434/v1", "qwen2.5-coder:7b")
    assert resolved.local and resolved.capabilities.input_price == 0.0
    assert resolved.capabilities.tool_calling is None
    assert resolved.sources["input_price"] == "local"
    docker = registry().resolve(OPENAI, "http://host.docker.internal:1234/v1", "x")
    assert docker.local


def test_user_values_win_and_produce_warnings() -> None:
    overrides = ModelCapabilities(tool_calling=False, context_window=8_000, input_price=1.5)
    resolved = registry().resolve(OPENAI, "https://api.openai.com/v1", "gpt-4.1-mini", overrides)
    caps = resolved.capabilities
    assert (caps.tool_calling, caps.context_window, caps.input_price) == (False, 8_000, 1.5)
    assert caps.output_price == 1.6, "fields not overridden still come from the registry"
    assert resolved.sources["input_price"] == "override"
    assert len(resolved.warnings) == 2


def test_litellm_uses_vendor_prices_from_the_model_prefix() -> None:
    resolved = registry().resolve(ProviderKind.LITELLM, "", "gemini/gemini-2.0-flash")
    assert resolved.preset == "litellm" and resolved.capabilities.input_price == 0.1


def test_registry_rejects_models_of_unknown_vendors() -> None:
    with pytest.raises(ValueError, match="unknown vendors"):
        parse_registry({"vendors": {}, "presets": [], "models": [{"id": "m", "vendor": "x"}]})


def test_registry_api_and_provider_capabilities(client: TestClient) -> None:
    data = client.get("/api/v1/providers/registry").json()
    assert "ollama" in [p["key"] for p in data["presets"]]
    assert any(m["id"] == "claude-opus-5-5" for m in data["models"])

    resolved = client.get(
        "/api/v1/providers/registry/resolve",
        params={
            "kind": "openai_compatible",
            "base_url": "https://api.groq.com/openai/v1",
            "model": "llama-3.3-70b-versatile",
        },
    ).json()
    assert resolved["vision"] is False and resolved["preset"] == "groq"

    created = client.post(
        "/api/v1/providers",
        json={
            "name": "Local",
            "kind": "openai_compatible",
            "base_url": "http://localhost:11434/v1",
            "model": "qwen2.5-coder:7b",
            "capabilities": {"tool_calling": True, "context_window": 32768},
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["overrides"] == {
        "context_window": 32768,
        "max_output_tokens": None,
        "tool_calling": True,
        "vision": None,
        "streaming": None,
        "input_price": None,
        "output_price": None,
    }
    assert body["capabilities"]["tool_calling"] is True and body["capabilities"]["local"]
    [listed] = client.get("/api/v1/providers").json()
    assert listed["capabilities"]["context_window"] == 32768, "overrides are stored"

    bad = client.post(
        "/api/v1/providers",
        json={
            "name": "X",
            "kind": "openai_compatible",
            "base_url": "https://x.example/v1",
            "model": "m",
            "capabilities": {"input_price": -1},
        },
    )
    assert bad.status_code == 422
