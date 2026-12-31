"""From a request to an agreed specification (ADR 0022).

The product owner asks what is missing before anything is planned. Its replies are data:
they are parsed into questions and never run.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import uuid
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from agentforge import prototypes, run_marks, run_permissions
from agentforge.acceptance import TEST_TASK_TITLE
from agentforge.agent.roles import extract_json
from agentforge.agent.run_manager import RunManager
from agentforge.agents_service import AgentService
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.gitops import commit_file, read_file, require_repository
from agentforge.identity import actor_name, project_for_new_rows
from agentforge.models import (
    DraftTask,
    Question,
    QuestionRound,
    RunMode,
    SpecDraft,
    SpecRecord,
    utcnow,
)
from agentforge.provider_service import ProviderService
from agentforge.providers.base import Message, ProviderError
from agentforge.storage_contract import StorageBackend

MAX_ROUNDS = 3
MAX_PROTOTYPES = 5
MAX_QUESTIONS = 5
MAX_TITLE_CHARS = 80

INTERVIEW_PROMPT = f"""Role: PRODUCT OWNER. Nothing is planned yet. Find what is missing
from the request: business rules, edge cases, scope and how success is checked. Ask only what
would change what gets built, at most {MAX_QUESTIONS} questions, with choices where they help.
Do not repeat answered questions. If nothing material is open, return an empty list.
Reply with ONLY this JSON:
{{"questions": [{{"text": "the question", "choices": ["option", "option"]}}]}}"""


DRAFT_PROMPT = """Role: PRODUCT OWNER. Write the specification and plan for the request,
using the recorded answers and feedback. Acceptance criteria must be checkable. Split the work
into tasks small enough for one worker each; `depends_on` lists numbers (from 1) of earlier
tasks, and `files` lists every file that task changes or creates. Do not add a task for writing
the acceptance tests: it is added for you.
Reply with ONLY this JSON:
{"goal": "...", "non_goals": ["..."], "acceptance_criteria": ["..."], "files": ["path"],
 "test_plan": "...",
 "tasks": [{"title": "...", "detail": "...", "depends_on": [], "files": ["path"]}]}"""


class _Interview(BaseModel):
    questions: list[Question] = Field(max_length=20)


class SpecService:
    def __init__(
        self,
        storage: StorageBackend,
        providers: ProviderService,
        agents: AgentService,
        data_dir: Path,
    ) -> None:
        self._data_dir = data_dir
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

    async def start_prototype(self, spec_id: str, runs: RunManager) -> SpecRecord:
        """Start a task that builds something to react to, away from the real branches."""
        spec = await self.get(spec_id)
        if spec.status != "ready":
            raise ConflictError("spec_not_ready", "Answer the open questions first.")
        if len(spec.feedback) >= MAX_PROTOTYPES:
            raise ConflictError("too_many_prototypes", "Write the spec from what you have.")
        workspace = Path(spec.workspace)
        await require_repository(workspace)
        branch = f"{prototypes.BRANCH_PREFIX}{spec.id[:8]}-{len(spec.feedback) + 1}"
        target = prototypes.folder(self._data_dir, spec.id)
        root = await prototypes.open_branch(workspace, target, branch)
        try:
            lineup = await self._agents.resolve(RunMode.SINGLE, spec.provider_id, None, None)
            run = await runs.start(
                "Build a small throwaway prototype of the request below so the owner can react "
                "to it: a UI mock or one thin slice. Skip tests and polish.\n\n" + spec.request,
                lineup,
                root,
                RunMode.SINGLE,
                provider_id=spec.provider_id,
                permissions=await run_permissions.resolve(self._storage, None),
                context=document(spec),
                verify=False,  # thrown away, never reviewed or published
                private_source=await run_marks.private_spec(self._storage, spec.id),
            )
        except BaseException:
            await prototypes.discard(workspace, target, branch)
            raise
        return await self._save(
            spec, status="prototyping", prototype_branch=branch, prototype_run_id=run.id
        )

    async def finish_prototype(self, spec_id: str, feedback: str, runs: RunManager) -> SpecRecord:
        """Record the owner's reaction and discard the prototype."""
        spec = await self.get(spec_id)
        if spec.status != "prototyping" or spec.prototype_branch is None:
            raise ConflictError("no_prototype", "There is no prototype to react to.")
        if spec.prototype_run_id is not None:
            run = await runs.get(spec.prototype_run_id)
            if not run.status.is_terminal:
                raise ConflictError("prototype_running", "Wait for the task, or cancel it.")
        target = prototypes.folder(self._data_dir, spec.id)
        await prototypes.discard(Path(spec.workspace), target, spec.prototype_branch)
        return await self._save(
            spec,
            status="ready",
            prototype_branch=None,
            feedback=[*spec.feedback, feedback],
        )

    async def write_draft(self, spec_id: str) -> SpecRecord:
        """Have the product owner write the spec, and commit it to the repository."""
        spec = await self.get(spec_id)
        if spec.status not in ("ready", "drafted", "approved"):
            raise ConflictError("spec_not_ready", "Answer the open questions first.")
        await require_repository(Path(spec.workspace))  # before the model is asked
        reply = await self.ask(spec, DRAFT_PROMPT, document(spec))
        try:
            draft = SpecDraft.model_validate(extract_json(reply))
        except (ValueError, ValidationError) as exc:
            raise AppError(
                "bad_model_reply", "The model didn't return a usable spec. Try again.", 502
            ) from exc
        draft = tests_first(draft)
        return await self._commit(spec, render(spec, draft), draft=draft)

    async def edit(self, spec_id: str, content: str) -> SpecRecord:
        """The owner's own wording, committed as the next version."""
        spec = await self.get(spec_id)
        if spec.draft is None:
            raise ConflictError("no_draft", "Write the spec first.")
        return await self._commit(spec, content.rstrip() + "\n")

    async def approve(self, spec_id: str) -> SpecRecord:
        """The owner's yes, bound to the exact text in the repository."""
        spec = await self.get(spec_id)
        if spec.status != "drafted" or spec.path is None:
            raise ConflictError("nothing_to_approve", "There is no spec waiting for sign-off.")
        await self._require_unchanged(spec)
        return await self._save(
            spec,
            status="approved",
            approved_hash=digest(spec.body),
            approved_by=actor_name(),
            approved_at=utcnow(),
        )

    async def send_back(self, spec_id: str, reason: str) -> SpecRecord:
        spec = await self.get(spec_id)
        if spec.status != "drafted":
            raise ConflictError("nothing_to_approve", "There is no spec waiting for sign-off.")
        return await self._save(spec, status="ready", feedback=[*spec.feedback, reason])

    async def require_approved(self, spec_id: str) -> SpecRecord:
        """The gate: no work starts for a spec that isn't approved as it now reads."""
        spec = await self.get(spec_id)
        if spec.status != "approved":
            raise ConflictError("spec_not_approved", "The owner has to approve the spec first.")
        await self._require_unchanged(spec)
        return spec

    async def _require_unchanged(self, spec: SpecRecord) -> None:
        """A file edited after it was written or approved reopens the sign-off."""
        assert spec.path is not None
        text = await asyncio.to_thread(read_file, Path(spec.workspace), spec.path)
        if text is None:
            raise ConflictError("spec_missing", "The spec file is gone from the repository.")
        if text == spec.body:
            return
        await self._save(
            spec, status="drafted", body=text, version=spec.version + 1, approved_hash=None
        )
        raise ConflictError("spec_changed", "The spec file changed. It needs sign-off again.")

    async def _commit(self, spec: SpecRecord, body: str, **changes: object) -> SpecRecord:
        path = spec.path or f"docs/specs/{spec.id[:8]}-{slug(spec.title)}.md"
        version = spec.version + 1
        await commit_file(Path(spec.workspace), path, body, f"spec: {spec.title} (v{version})")
        return await self._save(
            spec,
            status="drafted",
            path=path,
            body=body,
            version=version,
            approved_hash=None,
            approved_by=None,
            approved_at=None,
            **changes,
        )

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
    if spec.feedback:
        lines += ["", "## Owner feedback", ""]
        lines += [f"- {text}" for text in spec.feedback]
    return "\n".join(lines) + "\n"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "spec"


def tests_first(draft: SpecDraft) -> SpecDraft:
    """Put writing the acceptance tests before every implementation task."""
    first = DraftTask(
        title=TEST_TASK_TITLE,
        detail="Turn each acceptance criterion of the spec into a test. Mark each as an expected "
        "failure, so the project's checks stay green until the task that implements it "
        "removes the mark.",
    )
    rest = []
    for number, task in enumerate(draft.tasks, start=2):
        later = sorted({d + 1 for d in task.depends_on if 0 < d + 1 < number} - {1})
        rest.append(task.model_copy(update={"depends_on": [1, *later]}))
    return draft.model_copy(update={"tasks": [first, *rest]})


def render(spec: SpecRecord, draft: SpecDraft) -> str:
    def bullets(items: list[str], mark: str = "-") -> list[str]:
        return [f"{mark} {item}" for item in items] or ["- None."]

    lines = [f"# {spec.title}", "", "## Goal", "", draft.goal, "", "## Non-goals", ""]
    lines += bullets(draft.non_goals)
    lines += ["", "## Acceptance criteria", "", *bullets(draft.acceptance_criteria, "- [ ]")]
    lines += ["", "## Files touched", "", *bullets(draft.files)]
    lines += ["", "## Test plan", "", draft.test_plan or "Run the acceptance tests."]
    lines += ["", "## Tasks", ""]
    for number, task in enumerate(draft.tasks, start=1):
        after = ", ".join(str(d) for d in task.depends_on)
        suffix = f" (after {after})" if after else ""
        lines.append(f"{number}. **{task.title}**{suffix} {task.detail}".rstrip())
        if task.files:
            lines.append(f"   Files: {', '.join(task.files)}")
    # The request and what was settled about it, without repeating the title.
    lines += ["", *document(spec).splitlines()[2:]]
    return "\n".join(lines) + "\n"
