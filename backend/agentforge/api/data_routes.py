"""HTTP routes for export, import and retention (#27). Owners only (projects.required_role)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response

from agentforge.data_transfer import MAX_BYTES, ImportResult
from agentforge.errors import AppError
from agentforge.models import PruneCounts
from agentforge.retention import RetentionRules
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]


@router.get("/api/v1/data/export")
async def export_data(services: ServicesDep, history: bool = True) -> Response:
    document = await services.data.export(history=history)
    return Response(
        document,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="agentforge-export.json"'},
    )


@router.post("/api/v1/data/import", response_model=ImportResult)
async def import_data(
    request: Request,
    services: ServicesDep,
    apply_settings: bool = False,
    acknowledged: Annotated[str | None, Query(min_length=64, max_length=64)] = None,
) -> ImportResult:
    """The request body is the export file itself, read only up to the size limit."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BYTES:
            raise AppError("import_too_large", "An import can be at most 50 MB.", 413)
    try:
        document = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AppError("import_invalid", "The file is not UTF-8 text.") from exc
    return await services.data.import_document(
        document, apply_settings=apply_settings, acknowledged=acknowledged
    )


@router.get("/api/v1/data/retention", response_model=RetentionRules)
async def get_retention(services: ServicesDep) -> RetentionRules:
    return await services.retention.rules()


@router.post("/api/v1/data/retention/preview", response_model=PruneCounts)
async def preview_retention(body: RetentionRules, services: ServicesDep) -> PruneCounts:
    return await services.retention.preview(body)


@router.put("/api/v1/data/retention", response_model=PruneCounts)
async def set_retention(body: RetentionRules, services: ServicesDep) -> PruneCounts:
    return await services.retention.save(body)
