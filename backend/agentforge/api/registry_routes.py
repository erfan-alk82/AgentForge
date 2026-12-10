"""HTTP routes for the provider registry: presets, known models and capability lookups."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from agentforge.api.schemas import CapabilitiesOut
from agentforge.models import ModelCapabilities, ProviderKind
from agentforge.provider_registry import registry

router = APIRouter()


class VendorOut(BaseModel):
    id: str
    label: str
    pricing_url: str
    prices_as_of: str


class PresetOut(BaseModel):
    key: str
    label: str
    kind: ProviderKind
    base_url: str
    default_model: str
    needs_key: bool
    local: bool
    vendor: str | None
    docs_url: str | None


class KnownModelOut(ModelCapabilities):
    id: str
    vendor: str
    note: str | None


class RegistryOut(BaseModel):
    note: str
    vendors: list[VendorOut]
    presets: list[PresetOut]
    models: list[KnownModelOut]


@router.get("/api/v1/providers/registry", response_model=RegistryOut)
async def provider_registry() -> RegistryOut:
    data = registry()
    return RegistryOut(
        note=data.note,
        vendors=[VendorOut(**vars(v)) for v in data.vendors.values()],
        presets=[PresetOut(**vars(p)) for p in data.presets],
        models=[
            KnownModelOut(id=m.id, vendor=m.vendor, note=m.note, **m.capabilities.model_dump())
            for m in data.models
        ],
    )


@router.get("/api/v1/providers/registry/resolve", response_model=CapabilitiesOut)
async def resolve_capabilities(
    kind: ProviderKind,
    model: Annotated[str, Query(min_length=1, max_length=200)],
    base_url: Annotated[str, Query(max_length=500)] = "",
) -> CapabilitiesOut:
    """What a provider would be able to do, before saving it (no overrides applied)."""
    return CapabilitiesOut.of(registry().resolve(kind, base_url, model))
