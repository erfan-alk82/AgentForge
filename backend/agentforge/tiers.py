"""Model tiers (ADR 0024).

Agents, specs and workflows name a tier. A project maps each tier to a provider;
a tier without a mapping picks a connected model that meets its requirements.
"""

from __future__ import annotations

from agentforge.models import ModelRequirements, ModelTier

REQUIREMENTS: dict[ModelTier, ModelRequirements] = {
    "local": ModelRequirements(local_only=True),
    "economy": ModelRequirements(max_input_price=1.0),
    "mid": ModelRequirements(tool_calling=True),
    "strong": ModelRequirements(tool_calling=True, min_context=128_000),
}
