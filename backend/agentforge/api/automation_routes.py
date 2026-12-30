"""Optional webhooks, and reading and importing milestones, Projects and epics (#207)."""

from __future__ import annotations

import hashlib
import hmac
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from agentforge import planning
from agentforge.errors import AppError
from agentforge.identity import LOCAL_PRINCIPAL, current_principal
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
# Under "github:", so it is stored sealed.
SECRET_KEY = "github:webhook"
SEEN_KEY = "webhook_deliveries"
MAX_BODY = 1_000_000
KEPT = 200


class WebhookIn(BaseModel):
    # Typed by the person here and at GitHub; it is never sent back.
    secret: str | None = Field(default=None, min_length=16, max_length=200)


class WebhookOut(BaseModel):
    enabled: bool


@router.get("/api/v1/integrations/github/webhook")
async def webhook_state(services: ServicesDep) -> WebhookOut:
    return WebhookOut(enabled=bool(await services.storage.get_setting(SECRET_KEY)))


@router.put("/api/v1/integrations/github/webhook")
async def set_webhook(body: WebhookIn, services: ServicesDep) -> WebhookOut:
    if not (current_principal.get() or LOCAL_PRINCIPAL).is_admin:
        raise AppError("forbidden", "Only an administrator sets up webhooks.", status_code=403)
    value = {"secret": body.secret} if body.secret else None
    await services.storage.set_setting(SECRET_KEY, value)
    return WebhookOut(enabled=bool(value))


@router.post("/api/v1/webhooks/github", status_code=202)
async def receive(request: Request, services: ServicesDep) -> dict[str, str]:
    """A hint to look again. Nothing in the delivery is believed or used."""
    stored = await services.storage.get_setting(SECRET_KEY)
    if not stored:
        raise AppError("webhooks_off", "Webhooks are not set up.", status_code=404)
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise AppError("too_large", "That delivery is too large.", status_code=413)
    expected = "sha256=" + hmac.new(stored["secret"].encode(), body, hashlib.sha256).hexdigest()
    sent = request.headers.get("x-hub-signature-256", "")
    if not hmac.compare_digest(expected.encode(), sent.encode("utf-8", "replace")):
        raise AppError("bad_signature", "The signature does not match.", status_code=401)
    # The signature covers the body, not the delivery id, so both are remembered.
    mark = hashlib.sha256(body).hexdigest()
    delivery = request.headers.get("x-github-delivery", "")[:64]
    seen = (await services.storage.get_setting(SEEN_KEY) or {}).get("seen", [])
    if mark in seen or (delivery and delivery in seen):
        return {"result": "repeated"}
    marks = [*seen, mark, *([delivery] if delivery else [])][-KEPT * 2 :]
    await services.storage.set_setting(SEEN_KEY, {"seen": marks})
    labels = getattr(request.app.state, "labels", None)
    if labels is not None:
        labels.hint.set()
    return {"result": "accepted"}


class ImportIn(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    milestone: int | None = Field(default=None, ge=1)
    epic: int | None = Field(default=None, ge=1)


@router.get("/api/v1/repos/{owner}/{name}/planning")
async def read_planning(owner: str, name: str, services: ServicesDep) -> planning.Planning:
    return await planning.read(services, f"{owner}/{name}")


@router.post("/api/v1/repos/{owner}/{name}/planning/import", status_code=201)
async def import_planning(
    owner: str, name: str, body: ImportIn, services: ServicesDep
) -> list[dict[str, Any]]:
    tasks = await planning.import_tasks(
        services,
        f"{owner}/{name}",
        body.provider_id,
        milestone=body.milestone,
        epic=body.epic,
    )
    return [{"id": t.id, "title": t.title, "status": t.status} for t in tasks]
