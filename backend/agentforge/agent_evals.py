"""An agent's own evaluation tests: kept per project, run on demand, carried by packages (#197)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agentforge.agents_service import AgentService
from agentforge.models import ModelParams
from agentforge.packages import EvalCase
from agentforge.provider_service import ProviderService
from agentforge.storage_contract import StorageBackend

SETTING = "agent_evals"
MAX_CASES = 50


@dataclass(frozen=True)
class EvalResult:
    agent: str
    name: str
    passed: bool
    detail: str


async def stored(storage: StorageBackend) -> dict[str, list[EvalCase]]:
    value = await storage.get_setting(SETTING)
    items = value.items() if isinstance(value, dict) else []
    return {key: [EvalCase.model_validate(case) for case in cases] for key, cases in items}


async def save(storage: StorageBackend, changes: dict[str, list[EvalCase]]) -> None:
    value = await storage.get_setting(SETTING)
    merged: dict[str, Any] = dict(value) if isinstance(value, dict) else {}
    for agent_id, cases in changes.items():
        if cases:
            merged[agent_id] = [case.model_dump() for case in cases]
        else:
            merged.pop(agent_id, None)
    await storage.set_setting(SETTING, merged)


async def run_cases(
    providers: ProviderService,
    provider_id: str,
    agent: str,
    instructions: str,
    params: ModelParams,
    cases: list[EvalCase],
) -> list[EvalResult]:
    """Send each prompt with the agent's instructions and no tools, and check the reply."""
    results = []
    for case in cases:
        reply = await providers.try_prompt(provider_id, case.prompt, instructions, params)
        if not reply.ok:
            results.append(EvalResult(agent, case.name, False, reply.message))
            continue
        text = reply.message.casefold()
        problems = [f"missing “{s}”" for s in case.expect if s.casefold() not in text]
        problems += [f"should not say “{s}”" for s in case.reject if s.casefold() in text]
        results.append(EvalResult(agent, case.name, not problems, "; ".join(problems) or "passed"))
    return results


async def evaluate_agent(
    storage: StorageBackend,
    agents: AgentService,
    providers: ProviderService,
    agent_id: str,
    provider_id: str,
) -> list[EvalResult]:
    agent = await agents.get(agent_id)
    cases = (await stored(storage)).get(agent_id, [])
    return await run_cases(
        providers, provider_id, agent.name, agent.instructions, agent.params, cases
    )
