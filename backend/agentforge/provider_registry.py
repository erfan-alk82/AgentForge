"""Known providers and models: presets for the UI and capabilities for model selection.

The data lives in provider_registry.json (vendor-documented values, null when
unknown, prices with an "as of" date). A provider's capabilities are resolved from:

1. the user's own values on the provider (they always win),
2. the registry entry for the model (context window, tools, vision, ...),
3. where it runs: local servers cost nothing; prices apply only when the model is
   reached on its vendor's own API (or through LiteLLM, which calls the vendor).
   Through another host such as OpenRouter the price is the host's, so it is unknown.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from typing import Literal
from urllib.parse import urlsplit

from agentforge.models import ModelCapabilities, ProviderKind

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal"})
SMALL_CONTEXT_TOKENS = 32_000
CAPABILITY_FIELDS = tuple(ModelCapabilities.model_fields)
PRICE_FIELDS = ("input_price", "output_price")

Source = Literal["override", "registry", "local"]


@dataclass(frozen=True)
class Vendor:
    id: str
    label: str
    pricing_url: str
    prices_as_of: str


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    kind: ProviderKind
    base_url: str
    default_model: str
    needs_key: bool
    local: bool
    vendor: str | None
    docs_url: str | None


@dataclass(frozen=True)
class KnownModel:
    id: str
    vendor: str
    capabilities: ModelCapabilities
    note: str | None = None


@dataclass(frozen=True)
class ResolvedCapabilities:
    capabilities: ModelCapabilities
    local: bool
    preset: str | None
    known_model: str | None
    # Where each known value came from.
    sources: dict[str, Source] = field(default_factory=dict)
    prices_as_of: str | None = None
    pricing_url: str | None = None
    note: str | None = None
    warnings: tuple[str, ...] = ()

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float | None:
        """USD for the given usage, or None when a price is unknown."""
        caps = self.capabilities
        if caps.input_price is None or caps.output_price is None:
            return None
        return (input_tokens * caps.input_price + output_tokens * caps.output_price) / 1e6


@dataclass(frozen=True)
class Registry:
    note: str
    vendors: dict[str, Vendor]
    presets: tuple[Preset, ...]
    models: tuple[KnownModel, ...]

    def preset_for(self, kind: ProviderKind, base_url: str) -> Preset | None:
        if kind is ProviderKind.LITELLM:
            return next((p for p in self.presets if p.kind is ProviderKind.LITELLM), None)
        host = _host(base_url)
        return next(
            (p for p in self.presets if p.base_url and _host(p.base_url) == host),
            None,
        )

    def model(self, model_id: str) -> KnownModel | None:
        """Exact id, or the part after a host prefix such as "openai/" or "gemini/"."""
        wanted = model_id.strip().lower()
        candidates = (wanted, wanted.rsplit("/", 1)[-1])
        by_id = {m.id: m for m in self.models}
        return next((by_id[c] for c in candidates if c in by_id), None)

    def resolve(
        self,
        kind: ProviderKind,
        base_url: str,
        model_id: str,
        overrides: ModelCapabilities | None = None,
    ) -> ResolvedCapabilities:
        preset = self.preset_for(kind, base_url)
        known = self.model(model_id)
        local = _host(base_url) in LOCAL_HOSTS or bool(preset and preset.local)
        values: dict[str, object] = {}
        sources: dict[str, Source] = {}

        if known is not None:
            vendor_prices = _vendor_prices_apply(preset, known)
            for name, value in known.capabilities.model_dump().items():
                if value is None or (name in PRICE_FIELDS and not vendor_prices):
                    continue
                values[name], sources[name] = value, "registry"
        if local:
            for name in PRICE_FIELDS:
                values[name], sources[name] = 0.0, "local"
        for name, value in (overrides or ModelCapabilities()).model_dump().items():
            if value is not None:
                values[name], sources[name] = value, "override"

        capabilities = ModelCapabilities(**values)
        vendor = self.vendors.get(known.vendor) if known else None
        from_registry = any(sources.get(n) == "registry" for n in PRICE_FIELDS)
        return ResolvedCapabilities(
            capabilities=capabilities,
            local=local,
            preset=preset.key if preset else None,
            known_model=known.id if known else None,
            sources=sources,
            prices_as_of=vendor.prices_as_of if vendor and from_registry else None,
            pricing_url=vendor.pricing_url if vendor else None,
            note=known.note if known else None,
            warnings=tuple(_warnings(capabilities)),
        )


def _vendor_prices_apply(preset: Preset | None, known: KnownModel) -> bool:
    if preset is None:
        return False  # a proxy or self-hosted endpoint: its own prices
    if preset.kind is ProviderKind.LITELLM:
        return True  # LiteLLM calls the vendor's API directly
    return preset.vendor == known.vendor


def _warnings(caps: ModelCapabilities) -> list[str]:
    warnings = []
    if caps.tool_calling is False:
        warnings.append(
            "This model does not support tool calling: agents can't read files, edit or run "
            "commands with it. Use it for chat only."
        )
    if caps.context_window is not None and caps.context_window < SMALL_CONTEXT_TOKENS:
        warnings.append(
            f"Small context window ({caps.context_window:,} tokens): long tasks may not fit."
        )
    return warnings


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


@cache
def registry() -> Registry:
    """The bundled registry (read once)."""
    text = resources.files("agentforge").joinpath("provider_registry.json").read_text("utf-8")
    return parse_registry(json.loads(text))


def parse_registry(data: dict[str, object]) -> Registry:
    vendors_raw = data.get("vendors")
    presets_raw = data.get("presets")
    models_raw = data.get("models")
    if not (
        isinstance(vendors_raw, dict)
        and isinstance(presets_raw, list)
        and isinstance(models_raw, list)
    ):
        raise ValueError("The provider registry needs vendors, presets and models.")
    vendors = {key: Vendor(id=key, **value) for key, value in vendors_raw.items()}
    presets = tuple(Preset(**{**item, "kind": ProviderKind(item["kind"])}) for item in presets_raw)
    models = tuple(
        KnownModel(
            id=item["id"].lower(),
            vendor=item["vendor"],
            capabilities=ModelCapabilities(
                **{k: v for k, v in item.items() if k in CAPABILITY_FIELDS}
            ),
            note=item.get("note"),
        )
        for item in models_raw
    )
    unknown = {m.vendor for m in models} - set(vendors)
    if unknown:
        raise ValueError(f"Models name unknown vendors: {', '.join(sorted(unknown))}.")
    return Registry(str(data.get("note", "")), vendors, presets, models)
