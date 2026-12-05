"""Team workflow: planner -> executor (per step) -> reviewer, with one bounded revision.

The supervisor is this deterministic Python code, not an LLM: it decides the
order of agents, enforces limits and validates every structured output. Models
are only used where judgment is needed (planning, doing, reviewing). Approval
rules are unchanged: the executor's writes and commands still need the user.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from agentforge.agent.loop import AgentLoop, Emit, RequestApproval, UsageMeter
from agentforge.agent.tools import CORE_TOOLS, Tool
from agentforge.agent.workspace import Workspace
from agentforge.providers import ChatProvider, Usage

MAX_PLAN_STEPS = 8
MAX_REVISIONS = 1
MAX_SUMMARY_CHARS = 2000
# Defaults are core tools; integration tools are added by the run manager when connected.
READ_ONLY_TOOLS: tuple[Tool, ...] = tuple(t for t in CORE_TOOLS if not t.requires_approval)
READ_ONLY_ROLES = frozenset({"planner", "reviewer"})
TEAM_ROLES = ("planner", "executor", "reviewer")

PLANNER_PROMPT = f"""Role: PLANNER. You do not change anything.
Inspect the workspace with the read-only tools if useful, then break the user's
goal into 1-{MAX_PLAN_STEPS} concrete, verifiable steps in execution order. Keep
trivial goals to a single step.
Finish with ONLY this JSON (no prose around it):
{{"steps": [{{"title": "short imperative title", "detail": "what to do and how to verify it"}}]}}"""

EXECUTOR_PROMPT = """Role: EXECUTOR. Do exactly the current step of the plan, nothing
more. Earlier steps are done; do not redo them. Verify your work. Finish with a
short summary of what you changed and how you checked it."""

REVIEWER_PROMPT = """Role: REVIEWER. You do not change anything.
Check the work against the goal and the plan using the read-only tools (read the
changed files; do not trust summaries alone). Report real defects only.
Finish with ONLY this JSON (no prose around it):
{"verdict": "approve" | "revise", "summary": "one paragraph",
 "issues": ["actionable defect", ...]}"""


class PlanStep(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(default="", max_length=2000)


class Plan(BaseModel):
    steps: list[PlanStep] = Field(min_length=1, max_length=MAX_PLAN_STEPS)


class Review(BaseModel):
    verdict: Literal["approve", "revise"]
    summary: str = Field(default="", max_length=4000)
    issues: list[str] = Field(default_factory=list, max_length=20)


@dataclass(frozen=True)
class Member:
    """One team role: its model, extra instructions, tools and limits."""

    provider: ChatProvider
    instructions: str = ""
    tools: tuple[Tool, ...] = CORE_TOOLS
    max_steps: int = 25
    info: dict[str, Any] = field(default_factory=dict)

    def tools_for(self, role: str) -> tuple[Tool, ...]:
        if role in READ_ONLY_ROLES:
            # Planners and reviewers never change anything, whatever their configuration.
            allowed = tuple(t for t in self.tools if not t.requires_approval)
            return allowed or READ_ONLY_TOOLS
        return self.tools or CORE_TOOLS


@dataclass(frozen=True)
class StepResult:
    title: str
    summary: str


def extract_json(text: str) -> Any:
    """Parse the last top-level JSON object in a model reply (models add prose or fences).

    Objects nested inside an earlier match are skipped, so `{"steps": [{...}]}`
    yields the whole plan, not its last step.
    """
    decoder = json.JSONDecoder()
    found: dict[str, Any] | None = None
    position = 0
    while (start := text.find("{", position)) != -1:
        try:
            value, end = decoder.raw_decode(text, start)
        except ValueError:
            position = start + 1
            continue
        if isinstance(value, dict):
            found = value
        position = end
    if found is None:
        raise ValueError("no JSON object found")
    return found


def parse_plan(text: str, goal: str) -> tuple[Plan, bool]:
    """Return (plan, is_fallback). An unusable plan becomes one step: the goal."""
    try:
        return Plan.model_validate(extract_json(text)), False
    except (ValueError, ValidationError):
        return Plan(steps=[PlanStep(title="Complete the task", detail=goal[:2000])]), True


def parse_review(text: str) -> Review:
    """An unusable review counts as approval with the raw text as summary."""
    try:
        return Review.model_validate(extract_json(text))
    except (ValueError, ValidationError):
        return Review(verdict="approve", summary=text[:MAX_SUMMARY_CHARS])


class TeamWorkflow:
    """Same interface as AgentLoop (`run(task) -> str`, `usage`), so runs can use either."""

    def __init__(
        self,
        members: dict[str, Member],
        workspace: Workspace,
        *,
        emit: Emit,
        request_approval: RequestApproval,
        context: str = "",
    ) -> None:
        missing = [role for role in TEAM_ROLES if role not in members]
        if missing:
            raise ValueError(f"missing team roles: {missing}")
        self._members = members
        self._workspace = workspace
        self._emit = emit
        self._request_approval = request_approval
        self._context = context
        self._meter = UsageMeter()

    @property
    def usage(self) -> Usage:
        return self._meter.total

    async def run(self, task: str) -> str:
        if self._context:
            task = f"{self._context}\n\nCurrent task: {task}"
        plan = await self._plan(task)
        results = [await self._execute_step(task, plan, i) for i in range(len(plan.steps))]
        review = await self._review(task, plan, results)
        for revision in range(1, MAX_REVISIONS + 1):
            if review.verdict == "approve" or not review.issues:
                break
            results.append(await self._revise(task, plan, results, review, revision))
            review = await self._review(task, plan, results)
        return _final_report(results, review)

    # -- phases ---------------------------------------------------------------

    async def _plan(self, goal: str) -> Plan:
        text = await self._agent("planner", "Planning", PLANNER_PROMPT, goal)
        plan, is_fallback = parse_plan(text, goal)
        await self._emit(
            "plan.created",
            {"steps": [s.model_dump() for s in plan.steps], "fallback": is_fallback},
        )
        return plan

    async def _execute_step(self, goal: str, plan: Plan, index: int) -> StepResult:
        step = plan.steps[index]
        await self._emit("plan.step_started", {"index": index})
        brief = (
            f"Goal: {goal}\n\nPlan:\n{_plan_text(plan, current=index)}\n\n"
            f"Current step {index + 1}: {step.title}\n{step.detail}"
        )
        title = f"Step {index + 1}: {step.title}"
        summary = await self._agent("executor", title, EXECUTOR_PROMPT, brief)
        await self._emit("plan.step_completed", {"index": index, "summary": _clip(summary)})
        return StepResult(step.title, _clip(summary))

    async def _review(self, goal: str, plan: Plan, results: list[StepResult]) -> Review:
        brief = f"Goal: {goal}\n\nPlan:\n{_plan_text(plan)}\n\nWork done:\n{_results_text(results)}"
        text = await self._agent("reviewer", "Review", REVIEWER_PROMPT, brief)
        review = parse_review(text)
        await self._emit("review.completed", review.model_dump())
        return review

    async def _revise(
        self, goal: str, plan: Plan, results: list[StepResult], review: Review, round_: int
    ) -> StepResult:
        issues = "\n".join(f"- {issue}" for issue in review.issues)
        brief = (
            f"Goal: {goal}\n\nPlan:\n{_plan_text(plan)}\n\nWork done:\n{_results_text(results)}"
            f"\n\nThe reviewer found these defects. Fix them, then verify:\n{issues}"
        )
        title = f"Revision {round_}"
        summary = await self._agent("executor", title, EXECUTOR_PROMPT, brief)
        return StepResult(title, _clip(summary))

    async def _agent(self, role: str, title: str, prompt: str, brief: str) -> str:
        member = self._members[role]
        instructions = (
            f"\n\nAdditional instructions:\n{member.instructions}" if member.instructions else ""
        )
        await self._emit("agent.started", {"agent": role, "title": title, **member.info})
        before = self._meter.total
        loop = AgentLoop(
            member.provider,
            self._workspace,
            emit=self._emit,
            request_approval=self._request_approval,
            max_steps=member.max_steps,
            tools=member.tools_for(role),
            role_prompt=prompt + instructions,
            agent=role,
            meter=self._meter,
        )
        try:
            return await loop.run(brief)
        finally:
            used = self._meter.total
            await self._emit(
                "agent.finished",
                {
                    "agent": role,
                    "title": title,
                    "input_tokens": used.input_tokens - before.input_tokens,
                    "output_tokens": used.output_tokens - before.output_tokens,
                },
            )


def _plan_text(plan: Plan, current: int | None = None) -> str:
    lines = []
    for index, step in enumerate(plan.steps):
        marker = " <- current" if index == current else ""
        lines.append(f"{index + 1}. {step.title}{marker}")
    return "\n".join(lines)


def _results_text(results: list[StepResult]) -> str:
    return "\n".join(f"- {r.title}: {r.summary}" for r in results) or "(nothing yet)"


def _clip(text: str) -> str:
    return text if len(text) <= MAX_SUMMARY_CHARS else text[:MAX_SUMMARY_CHARS] + "…"


def _final_report(results: list[StepResult], review: Review) -> str:
    done = "\n".join(f"- {r.title}: {r.summary}" for r in results)
    verdict = (
        "Approved by reviewer" if review.verdict == "approve" else "Reviewer still has concerns"
    )
    report = f"{done}\n\n{verdict}: {review.summary}".strip()
    if review.verdict == "revise" and review.issues:
        report += "\n" + "\n".join(f"- {issue}" for issue in review.issues)
    return report
