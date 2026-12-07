"""Chat: plain conversations with a configured model.

Chats have no tools and never touch the workspace; they are for asking,
drafting and thinking things through. A message can be turned into a task in
the UI. History sent to the model is bounded so long chats stay affordable.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict

from agentforge.errors import AppError, NotFoundError
from agentforge.models import ChatMessageRecord, ChatRecord, utcnow
from agentforge.provider_service import ProviderService
from agentforge.providers import Message, ProviderError
from agentforge.storage import Storage

SYSTEM_PROMPT = """You are a helpful assistant inside AgentForge, a local-first agent platform.
Answer clearly and concisely. Use Markdown, and fenced code blocks for code.
You cannot see or change the user's files from this chat; if the user wants
something done on their computer, suggest turning the request into a task."""

MAX_HISTORY_MESSAGES = 40
MAX_HISTORY_CHARS = 60_000
TITLE_CHARS = 60
DEFAULT_TITLE = "New chat"


def make_title(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= TITLE_CHARS else line[: TITLE_CHARS - 1].rstrip() + "…"


def bounded_history(messages: list[ChatMessageRecord]) -> list[ChatMessageRecord]:
    """The most recent messages that fit the message and character budgets."""
    kept: list[ChatMessageRecord] = []
    used = 0
    for message in reversed(messages[-MAX_HISTORY_MESSAGES:]):
        used += len(message.content)
        if kept and used > MAX_HISTORY_CHARS:
            break
        kept.append(message)
    return list(reversed(kept))


class ChatService:
    def __init__(self, storage: Storage, providers: ProviderService) -> None:
        self._storage = storage
        self._providers = providers
        # One reply at a time per chat keeps the history consistent.
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def list(self) -> list[ChatRecord]:
        return await self._storage.list_chats()

    async def get(self, chat_id: str) -> ChatRecord:
        chat = await self._storage.get_chat(chat_id)
        if chat is None:
            raise NotFoundError("chat_not_found", "Chat not found.")
        return chat

    async def messages(self, chat_id: str) -> list[ChatMessageRecord]:
        await self.get(chat_id)
        return await self._storage.list_chat_messages(chat_id)

    async def create(self, provider_id: str, title: str | None = None) -> ChatRecord:
        await self._providers.get(provider_id)
        now = utcnow()
        chat = ChatRecord(
            id=uuid.uuid4().hex,
            title=title or DEFAULT_TITLE,
            provider_id=provider_id,
            created_at=now,
            updated_at=now,
        )
        return await self._storage.save_chat(chat)

    async def update(
        self, chat_id: str, *, title: str | None = None, provider_id: str | None = None
    ) -> ChatRecord:
        chat = await self.get(chat_id)
        if provider_id:
            await self._providers.get(provider_id)
        changed = chat.model_copy(
            update={
                "title": title or chat.title,
                "provider_id": provider_id or chat.provider_id,
                "updated_at": utcnow(),
            }
        )
        return await self._storage.save_chat(changed)

    async def delete(self, chat_id: str) -> None:
        await self.get(chat_id)
        await self._storage.delete_chat(chat_id)
        self._locks.pop(chat_id, None)

    async def send(self, chat_id: str, content: str) -> tuple[ChatMessageRecord, ChatMessageRecord]:
        """Ask the chat's model; both messages are saved only when the reply arrives."""
        async with self._locks[chat_id]:
            chat = await self.get(chat_id)
            history = bounded_history(await self._storage.list_chat_messages(chat_id))
            record = await self._providers.get(chat.provider_id)
            try:
                provider = self._providers.chat_provider(record)
                prompt = [
                    Message(role="system", content=SYSTEM_PROMPT),
                    *(Message(role=m.role, content=m.content) for m in history),  # type: ignore[arg-type]
                    Message(role="user", content=content),
                ]
                asked_at = utcnow()
                turn = await provider.chat(prompt, [])
            except ProviderError as exc:
                raise AppError(exc.code, exc.message, status_code=502) from exc
            user = ChatMessageRecord(
                id=uuid.uuid4().hex,
                chat_id=chat_id,
                role="user",
                content=content,
                created_at=asked_at,
            )
            reply = ChatMessageRecord(
                id=uuid.uuid4().hex,
                chat_id=chat_id,
                role="assistant",
                content=turn.text or "(The model returned an empty reply.)",
                created_at=utcnow(),
                input_tokens=turn.usage.input_tokens,
                output_tokens=turn.usage.output_tokens,
            )
            await self._storage.add_chat_message(user)
            await self._storage.add_chat_message(reply)
            title = make_title(content) if chat.title == DEFAULT_TITLE else chat.title
            await self._storage.save_chat(
                chat.model_copy(update={"title": title, "updated_at": reply.created_at})
            )
            return user, reply
