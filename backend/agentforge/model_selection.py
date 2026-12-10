"""Pick a provider for an agent from its model requirements.

Used only when an agent has requirements and no fixed provider. Capabilities come
from the provider registry (provider_registry.py): the user's own values, then
vendor data. A capability that is unknown does not count as met, so a choice is
never based on a guess; the explanation says which value to set.

Preference: the task's own model when it qualifies (no surprise switch), otherwise
the cheapest qualifying provider by input price, then the larger context window.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from agentforge.errors import AppError
from agentforge.models import ModelRequirements, ProviderRecord
from agentforge.provider_registry import ResolvedCapabilities


@dataclass(frozen=True)
class Selection:
    provider: ProviderRecord
    reason: str


def describe(req: ModelRequirements) -> str:
    """The requirements as a short phrase, e.g. "tool calling, ≥128K context"."""
    parts: list[str] = []
    if req.tool_calling:
        parts.append("tool calling")
    if req.min_context:
        parts.append(f"≥{_tokens(req.min_context)} context")
    if req.max_input_price is not None:
        parts.append(f"input ≤ ${req.max_input_price:g}/1M tokens")
    if req.local_only:
        parts.append("local only")
    return ", ".join(parts)


def unmet(req: ModelRequirements, caps: ResolvedCapabilities) -> list[str]:
    """Why a provider doesn't qualify; empty when it does."""
    c = caps.capabilities
    problems: list[str] = []
    if req.tool_calling and c.tool_calling is not True:
        problems.append("tool calling unknown" if c.tool_calling is None else "no tool calling")
    if req.min_context:
        if c.context_window is None:
            problems.append("context window unknown")
        elif c.context_window < req.min_context:
            problems.append(f"context {_tokens(c.context_window)}")
    if req.max_input_price is not None:
        if c.input_price is None:
            problems.append("price unknown")
        elif c.input_price > req.max_input_price:
            problems.append(f"input ${c.input_price:g}/1M")
    if req.local_only and not caps.local:
        problems.append("not local")
    return problems


def select(
    agent_name: str,
    req: ModelRequirements,
    providers: list[ProviderRecord],
    default_provider_id: str,
    capabilities: Callable[[ProviderRecord], ResolvedCapabilities],
) -> Selection:
    """The provider to use, with a one-line reason; raises when none qualifies."""
    wanted = describe(req)
    resolved = {p.id: capabilities(p) for p in providers}
    rejected = {p.id: unmet(req, resolved[p.id]) for p in providers}
    qualified = [p for p in providers if not rejected[p.id]]
    if not qualified:
        details = "; ".join(f"{p.name}: {', '.join(rejected[p.id])}" for p in providers)
        raise AppError(
            "no_matching_model",
            f"No AI provider meets {agent_name}'s requirements ({wanted}). "
            f"{details or 'No providers are configured.'} "
            "Set the missing values on a provider, or relax the requirements.",
        )
    default = next((p for p in qualified if p.id == default_provider_id), None)
    if default is not None:
        return Selection(default, f"The task's model {default.model} meets {wanted}.")

    def rank(p: ProviderRecord) -> tuple[float, int, str]:
        c = resolved[p.id].capabilities
        price = c.input_price if c.input_price is not None else float("inf")
        return (price, -(c.context_window or 0), p.name)

    chosen = min(qualified, key=rank)
    skipped = len(providers) - len(qualified)
    count = len(qualified)
    why = (
        f"Only provider that meets {wanted}"
        if count == 1
        else f"Cheapest of {count} providers that meet {wanted}"
    )
    if default_provider_id in rejected and rejected[default_provider_id]:
        why += f"; the task's model doesn't ({', '.join(rejected[default_provider_id])})"
    elif skipped:
        why += f"; {skipped} other{'s' if skipped != 1 else ''} didn't"
    return Selection(chosen, why + ".")


def _tokens(value: int) -> str:
    if value >= 1_000_000 and value % 1_000_000 == 0:
        return f"{value // 1_000_000}M"
    if value >= 1000:
        return f"{round(value / 1000)}K"
    return str(value)
