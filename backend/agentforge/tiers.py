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


def from_tier_down(tier: ModelTier) -> list[ModelTier]:
    """The tier and then each cheaper one."""
    ordered = list(REQUIREMENTS)
    return ordered[: ordered.index(tier) + 1][::-1]


def above(tier: ModelTier) -> list[ModelTier]:
    """Each tier that failed work may move up to, nearest first (ADR 0027).

    Nothing is above `local`, so local work never leaves the machine by moving up,
    and `default` names no tier at all.
    """
    if tier in ("default", "local"):
        return []
    ordered = list(REQUIREMENTS)
    return ordered[ordered.index(tier) + 1 :]
