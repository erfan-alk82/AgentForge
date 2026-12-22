"""From a request to an agreed specification (ADR 0022).

The product owner asks what is missing before anything is planned. Its replies are data:
they are parsed into questions and never run.
"""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field, ValidationError

from agentforge.agent.roles import extract_json
from agentforge.agents_service import AgentService
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.identity import actor_name, project_for_new_rows
from agentforge.models import Question, QuestionRound, SpecRecord, utcnow
from agentforge.provider_service import ProviderService
from agentforge.providers.base import Message, ProviderError
from agentforge.storage_contract import StorageBackend

MAX_ROUNDS = 3
MAX_QUESTIONS = 5
MAX_TITLE_CHARS = 80

INTERVIEW_PROMPT = f"""Role: PRODUCT OWNER. Nothing is planned yet. Find what is missing
from the request: business rules, edge cases, scope and how success is checked. Ask only what
would change what gets built, at most {MAX_QUESTIONS} questions, with choices where they help.
Do not repeat answered questions. If nothing material is open, return an empty list.
Reply with ONLY this JSON:
{{"questions": [{{"text": "the question", "choices": ["option", "option"]}}]}}"""


class _Interview(BaseModel):
    questions: list[Question] = Field(max_length=20)


class SpecService:
    def __init__(
        self, storage: StorageBackend, providers: ProviderService, agents: AgentService
    ) -> None:
        self._storage = storage
        self._providers = providers
        self._agents = agents

    async def list(self) -> list[SpecRecord]:
        return await self._storage.list_specs()

    async def get(self, spec_id: str) -> SpecRecord:
        spec = await self._storage.get_spec(spec_id)
        if spec is None:
            raise NotFoundError("spec_not_found", "Specification not found.")
        return spec

    async def create(self, request: str, workspace: str, provider_id: str) -> SpecRecord:
        now = utcnow()
        spec = SpecRecord(
            id=uuid.uuid4().hex,
            title=request.strip().splitlines()[0][:MAX_TITLE_CHARS],
            request=request.strip(),
            workspace=workspace,
            provider_id=provider_id,
            status="clarifying",
            created_at=now,
            updated_at=now,
            project_id=project_for_new_rows(),
            created_by=actor_name(),
        )
        return await self._interview(spec)

    async def answer(self, spec_id: str, answers: list[str]) -> SpecRecord:
        spec = await self.get(spec_id)
        if spec.status != "clarifying" or not spec.rounds:
            raise ConflictError("no_open_questions", "There are no open questions.")
        current = spec.rounds[-1]
        answers = [a.strip() for a in answers]
        if len(answers) != len(current.questions) or not all(answers):
            raise AppError("answers_incomplete", "Answer every question.")
        answered = current.model_copy(update={"answers": answers})
        spec = spec.model_copy(update={"rounds": [*spec.rounds[:-1], answered]})
        if len(spec.rounds) >= MAX_ROUNDS:
            return await self._save(spec, status="ready")
        return await self._interview(spec)

    async def _interview(self, spec: SpecRecord) -> SpecRecord:
        reply = await self.ask(spec, INTERVIEW_PROMPT, document(spec))
        try:
            found = _Interview.model_validate(extract_json(reply)).questions[:MAX_QUESTIONS]
        except (ValueError, ValidationError) as exc:
            # Never read an unusable reply as "nothing is unclear".
            raise AppError(
                "bad_model_reply", "The model didn't return questions. Try again.", 502
            ) from exc
        if not found:
            return await self._save(spec, status="ready")
        rounds = [*spec.rounds, QuestionRound(questions=found)]
        return await self._save(spec, status="clarifying", rounds=rounds)

    async def _save(self, spec: SpecRecord, **changes: object) -> SpecRecord:
        changed = spec.model_copy(update={**changes, "updated_at": utcnow()})
        await self._storage.save_spec(changed)
        return changed

    async def ask(self, spec: SpecRecord, system: str, user: str) -> str:
        """One completion from the product owner's model, or the chosen provider's."""
        provider_id = spec.provider_id
        project = await self._storage.get_project(spec.project_id)
        if project is not None:
            if project.po_instructions:
                system += f"\n\nProject instructions:\n{project.po_instructions}"
            if project.product_owner_agent_id:
                owner = await self._agents.get(project.product_owner_agent_id)
                provider_id = owner.provider_id or provider_id
        record = await self._providers.get(provider_id)
        messages = [Message(role="system", content=system), Message(role="user", content=user)]
        try:
            turn = await self._providers.chat_provider(record).chat(messages, [])
        except ProviderError as exc:
            raise AppError(exc.code, exc.message, status_code=502) from exc
        return turn.text


def document(spec: SpecRecord) -> str:
    """The specification so far, as Markdown: the request and every recorded answer."""
    lines = [f"# {spec.title}", "", "## Request", "", spec.request]
    answered = [
        (question.text, answer)
        for round_ in spec.rounds
        for question, answer in zip(round_.questions, round_.answers, strict=False)
    ]
    if answered:
        lines += ["", "## Answered questions", ""]
        lines += [f"- **{question}** {answer}" for question, answer in answered]
    return "\n".join(lines) + "\n"
