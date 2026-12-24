"""The models to compare, from a file the user writes.

The harness never opens AgentForge's database, so it can't read or change saved
providers, keys, memory or usage. A key is named by the environment variable that
holds it and is never written in the file.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agentforge.models import ModelCapabilities, ModelTier, ProviderKind, ProviderRecord, utcnow
from agentforge.provider_service import ProviderService


class ConfigError(Exception):
    """The models file can't be used."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tier: ModelTier
    name: str = Field(min_length=1, max_length=60)
    kind: ProviderKind = ProviderKind.OPENAI_COMPATIBLE
    base_url: str = ""
    model: str = Field(min_length=1)
    api_key_env: str = ""
    input_price: float | None = Field(default=None, ge=0)
    output_price: float | None = Field(default=None, ge=0)
    requests_per_minute: int | None = Field(default=None, ge=1)


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    models: list[_Model] = Field(min_length=1, max_length=20)


@dataclass(frozen=True)
class Target:
    """One model to run the tasks on."""

    tier: ModelTier
    record: ProviderRecord
    requests_per_minute: int | None = None

    @property
    def local(self) -> bool:
        return ProviderService.capabilities(self.record).local

    @property
    def priced(self) -> bool:
        caps = ProviderService.capabilities(self.record).capabilities
        return caps.input_price is not None and caps.output_price is not None


def load(path: Path, environ: Mapping[str, str]) -> list[Target]:
    try:
        data = _File.model_validate_json(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"Can't read {path}: {exc.strerror or exc}") from exc
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors(include_input=False)
        )
        raise ConfigError(f"{path} is not a valid models file: {problems}") from exc
    names = [m.name for m in data.models]
    if len(set(names)) != len(names):
        raise ConfigError("Every model needs its own name.")
    return [_target(m, environ) for m in data.models]


def _target(model: _Model, environ: Mapping[str, str]) -> Target:
    url = urlsplit(model.base_url)
    if url.username or url.password:
        raise ConfigError(f"{model.name}: put the key in an environment variable, not the URL.")
    if model.kind is not ProviderKind.LITELLM and url.scheme not in ("http", "https"):
        raise ConfigError(f"{model.name}: base_url must be an http or https address.")
    key = None
    if model.api_key_env:
        key = environ.get(model.api_key_env)
        if not key:
            raise ConfigError(f"{model.name}: set the {model.api_key_env} environment variable.")
    record = ProviderRecord(
        id=model.name,
        name=model.name,
        kind=model.kind,
        base_url=model.base_url,
        model=model.model,
        api_key=key,
        capabilities=ModelCapabilities(
            input_price=model.input_price, output_price=model.output_price
        ),
        created_at=utcnow(),
    )
    target = Target(model.tier, record, model.requests_per_minute)
    if key and url.scheme == "http" and not target.local:
        raise ConfigError(f"{model.name}: a key is only sent to a remote server over https.")
    return target
