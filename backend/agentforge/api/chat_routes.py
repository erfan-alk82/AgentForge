"""HTTP routes for chats: plain conversations with a model (no tools)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints

from agentforge.models import ChatMessageRecord, ChatRecord
from agentforge.services import Services, get_services

router = APIRouter()
ServicesDep = Annotated[Services, Depends(get_services)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50_000)]


class ChatCreate(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    title: Title | None = None


class ChatUpdate(BaseModel):
    title: Title | None = None
    provider_id: str | None = Field(default=None, max_length=64)


class ChatOut(BaseModel):
    id: str
    title: str
    provider_id: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, record: ChatRecord) -> ChatOut:
        return cls(**record.model_dump())


class ChatMessageOut(BaseModel):
    id: str
    role: str
    content: str
    created_at: datetime
    input_tokens: int
    output_tokens: int

    @classmethod
    def from_record(cls, record: ChatMessageRecord) -> ChatMessageOut:
        return cls(**record.model_dump(exclude={"chat_id"}))


class ChatDetailOut(ChatOut):
    messages: list[ChatMessageOut]


class SendIn(BaseModel):
    content: Content


class SendOut(BaseModel):
    user: ChatMessageOut
    reply: ChatMessageOut


@router.get("/api/v1/chats", response_model=list[ChatOut])
async def list_chats(services: ServicesDep) -> list[ChatOut]:
    return [ChatOut.from_record(c) for c in await services.chats.list()]


@router.post("/api/v1/chats", response_model=ChatOut, status_code=201)
async def create_chat(body: ChatCreate, services: ServicesDep) -> ChatOut:
    return ChatOut.from_record(await services.chats.create(body.provider_id, body.title))


@router.get("/api/v1/chats/{chat_id}", response_model=ChatDetailOut)
async def get_chat(chat_id: str, services: ServicesDep) -> ChatDetailOut:
    chat = await services.chats.get(chat_id)
    messages = await services.chats.messages(chat_id)
    return ChatDetailOut(
        **chat.model_dump(), messages=[ChatMessageOut.from_record(m) for m in messages]
    )


@router.patch("/api/v1/chats/{chat_id}", response_model=ChatOut)
async def update_chat(chat_id: str, body: ChatUpdate, services: ServicesDep) -> ChatOut:
    chat = await services.chats.update(chat_id, title=body.title, provider_id=body.provider_id)
    return ChatOut.from_record(chat)


@router.delete("/api/v1/chats/{chat_id}", status_code=204)
async def delete_chat(chat_id: str, services: ServicesDep) -> Response:
    await services.chats.delete(chat_id)
    return Response(status_code=204)


@router.post("/api/v1/chats/{chat_id}/messages/stream")
async def stream_message(chat_id: str, body: SendIn, services: ServicesDep) -> StreamingResponse:
    """Server-Sent Events: `delta` {text}, then `done` {user, reply} or `error` {message}."""
    await services.chats.get(chat_id)  # 404 before the stream starts

    async def events() -> AsyncIterator[str]:
        async for event in services.chats.stream(chat_id, body.content):
            kind = event["type"]
            if kind == "done":
                data = {
                    "user": ChatMessageOut.from_record(event["user"]).model_dump(mode="json"),
                    "reply": ChatMessageOut.from_record(event["reply"]).model_dump(mode="json"),
                }
            else:
                data = {k: v for k, v in event.items() if k != "type"}
            yield f"event: {kind}\ndata: {json.dumps(data)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/v1/chats/{chat_id}/messages", response_model=SendOut)
async def send_message(chat_id: str, body: SendIn, services: ServicesDep) -> SendOut:
    user, reply = await services.chats.send(chat_id, body.content)
    return SendOut(user=ChatMessageOut.from_record(user), reply=ChatMessageOut.from_record(reply))
