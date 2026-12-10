"""HTTP route for today's usage per provider against its budgets (Monitoring page)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from agentforge.budgets import today
from agentforge.models import ProviderLimits, ProviderUsage
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


class ProviderBudgetOut(BaseModel):
    provider_id: str
    name: str
    model: str
    limits: ProviderLimits
    today: ProviderUsage
    # Whether costs can be counted (the model's prices are known).
    priced: bool


class BudgetsOut(BaseModel):
    day: str
    providers: list[ProviderBudgetOut]


@router.get("/api/v1/monitoring/budgets", response_model=BudgetsOut)
async def provider_budgets(services: ServicesDep) -> BudgetsOut:
    day = today()
    usage = await services.storage.provider_usage(day)
    rows = []
    for record in await services.providers.list():
        caps = services.providers.capabilities(record).capabilities
        rows.append(
            ProviderBudgetOut(
                provider_id=record.id,
                name=record.name,
                model=record.model,
                limits=record.limits,
                today=usage.get(record.id, ProviderUsage()),
                priced=caps.input_price is not None and caps.output_price is not None,
            )
        )
    return BudgetsOut(day=day, providers=rows)
