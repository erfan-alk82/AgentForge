"""Graph workflows: agents connected by hand-offs, with bounded delegation.

A workflow is a small directed acyclic graph. Each node is an agent with a job;
an edge A -> B means B starts after A and receives A's result. Nodes run one at
a time in topological order, so approvals never overlap. Role decides what a
node does with its turn:

- planner: writes a plan (JSON). The next executor runs it step by step.
- executor: does its job (or the pending plan) with its tools.
- reviewer: checks all work so far and can send it back once to the last executor.

Every agent sees the whole team. When delegation is on, an agent may hand a
subtask to an agent downstream of it in the flow (`delegate_task`); delegated
agents cannot delegate further, and the number of delegations per run is
capped. Safety rules do not change: planners and reviewers stay read-only and
every write or command still needs the user's approval.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.loop import AgentLoop, Emit, RequestApproval, UsageMeter
from agentforge.agent.roles import (
    EXECUTOR_PROMPT,
    MAX_REVISIONS,
    PLANNER_PROMPT,
    REVIEWER_PROMPT,
    Member,
    Plan,
    Review,
    StepResult,
    clip,
    final_report,
    parse_plan,
    parse_review,
    plan_text,
    results_text,
)
from agentforge.agent.tool_base import Tool, string_arg
from agentforge.agent.workspace import Workspace
from agentforge.providers import Usage

MAX_STAGES = 8
MAX_DELEGATIONS = 6
ROLE_NAMES = {"planner": "PLANNER", "executor": "EXECUTOR", "reviewer": "REVIEWER"}

STAGE_EXECUTOR_PROMPT = """Role: EXECUTOR. Do your part of the goal, as described by your job
in the team. Results from earlier agents are in the brief; do not redo their work.
Verify your work. Finish with a short summary of what you changed and how you checked it."""

DELEGATED_PROMPT = """Role: {role}. Your teammate {by} handed you a subtask. Do only that
subtask{read_only}, check the result, and reply with a short summary. Do not reply with JSON."""


@dataclass(frozen=True)
class Stage:
    """One node of a workflow: who works, in which role, on what part."""

    id: str
    role: str
    name: str
    member: Member
    job: str = ""


@dataclass
class _RunState:
    outputs: dict[str, str] = field(default_factory=dict)
    results: list[StepResult] = field(default_factory=list)
    plan: Plan | None = None
    plan_pending: bool = False
    review: Review | None = None
    last_executor: Stage | None = None
    delegated: dict[str, list[str]] = field(default_factory=dict)
    delegations: int = 0


def topological_order(node_ids: Sequence[str], edges: Sequence[tuple[str, str]]) -> list[str]:
    """Kahn's algorithm, stable by the given node order. Raises ValueError on a cycle."""
    position = {node: index for index, node in enumerate(node_ids)}
    incoming = dict.fromkeys(node_ids, 0)
    for source, target in edges:
        if source not in incoming or target not in incoming:
            raise ValueError("edge refers to an unknown node")
        incoming[target] += 1
    order: list[str] = []
    ready = [node for node in node_ids if incoming[node] == 0]
    while ready:
        node = ready.pop(0)
        order.append(node)
        for source, target in edges:
            if source == node:
                incoming[target] -= 1
                if incoming[target] == 0:
                    ready.append(target)
        ready.sort(key=position.__getitem__)
    if len(order) != len(node_ids):
        raise ValueError("the workflow has a cycle")
    return order


def descendants(node: str, edges: Sequence[tuple[str, str]]) -> set[str]:
    found: set[str] = set()
    frontier = [node]
    while frontier:
        current = frontier.pop()
        for source, target in edges:
            if source == current and target not in found:
                found.add(target)
                frontier.append(target)
    return found


class GraphWorkflow:
    """Same interface as AgentLoop (`run(task) -> str`, `usage`), so runs can use either."""

    def __init__(
        self,
        stages: Sequence[Stage],
        edges: Sequence[tuple[str, str]],
        workspace: Workspace,
        *,
        emit: Emit,
        request_approval: RequestApproval,
        context: str = "",
        delegation: bool = True,
    ) -> None:
        if not stages or len(stages) > MAX_STAGES:
            raise ValueError(f"a workflow needs 1-{MAX_STAGES} agents")
        self._stages = {stage.id: stage for stage in stages}
        self._edges = list(edges)
        self._order = topological_order([s.id for s in stages], self._edges)
        self._workspace = workspace
        self._emit = emit
        self._request_approval = request_approval
        self._context = context
        self._delegation = delegation
        self._meter = UsageMeter()
        self._state = _RunState()

    @property
    def usage(self) -> Usage:
        return self._meter.total

    async def run(self, task: str) -> str:
        goal = f"{self._context}\n\nCurrent task: {task}" if self._context else task
        self._state = _RunState()
        for node in self._order:
            stage = self._stages[node]
            self._state.outputs[node] = await self._run_stage(stage, goal)
        return self._report()

    # -- stages ---------------------------------------------------------------

    async def _run_stage(self, stage: Stage, goal: str) -> str:
        if stage.role == "planner":
            return await self._plan(stage, goal)
        if stage.role == "reviewer":
            return await self._review_loop(stage, goal)
        self._state.last_executor = stage
        if self._state.plan_pending and self._state.plan is not None:
            self._state.plan_pending = False
            return await self._execute_plan(stage, goal, self._state.plan)
        brief = f"Goal: {goal}{self._handoff(stage)}"
        title = stage.job.splitlines()[0][:80] if stage.job else stage.name
        summary = clip(await self._agent(stage, title, STAGE_EXECUTOR_PROMPT, brief))
        self._state.results.append(StepResult(title, summary))
        return summary

    async def _plan(self, stage: Stage, goal: str) -> str:
        text = await self._agent(stage, "Planning", PLANNER_PROMPT, goal + self._handoff(stage))
        plan, is_fallback = parse_plan(text, goal)
        await self._emit(
            "plan.created",
            {"steps": [s.model_dump() for s in plan.steps], "fallback": is_fallback},
        )
        self._state.plan, self._state.plan_pending = plan, True
        return plan_text(plan)

    async def _execute_plan(self, stage: Stage, goal: str, plan: Plan) -> str:
        done: list[StepResult] = []
        for index, step in enumerate(plan.steps):
            await self._emit("plan.step_started", {"index": index})
            brief = (
                f"Goal: {goal}\n\nPlan:\n{plan_text(plan, current=index)}\n\n"
                f"Current step {index + 1}: {step.title}\n{step.detail}"
                f"{self._handoff(stage, skip=('planner',))}"
            )
            title = f"Step {index + 1}: {step.title}"
            summary = clip(await self._agent(stage, title, EXECUTOR_PROMPT, brief))
            await self._emit("plan.step_completed", {"index": index, "summary": summary})
            done.append(StepResult(step.title, summary))
        self._state.results.extend(done)
        return results_text(done)

    async def _review_loop(self, stage: Stage, goal: str) -> str:
        review = await self._review(stage, goal)
        for revision in range(1, MAX_REVISIONS + 1):
            executor = self._state.last_executor
            if review.verdict == "approve" or not review.issues or executor is None:
                break
            self._state.results.append(await self._revise(executor, goal, review, revision))
            review = await self._review(stage, goal)
        self._state.review = review
        return review.summary

    async def _review(self, stage: Stage, goal: str) -> Review:
        plan = f"\n\nPlan:\n{plan_text(self._state.plan)}" if self._state.plan else ""
        brief = f"Goal: {goal}{plan}\n\nWork done:\n{results_text(self._state.results)}"
        handoff = self._handoff(stage, skip=("planner", "executor"))
        text = await self._agent(stage, "Review", REVIEWER_PROMPT, brief + handoff)
        review = parse_review(text)
        await self._emit("review.completed", review.model_dump())
        return review

    async def _revise(self, executor: Stage, goal: str, review: Review, round_: int) -> StepResult:
        issues = "\n".join(f"- {issue}" for issue in review.issues)
        plan = f"\n\nPlan:\n{plan_text(self._state.plan)}" if self._state.plan else ""
        brief = (
            f"Goal: {goal}{plan}\n\nWork done:\n{results_text(self._state.results)}"
            f"\n\nThe reviewer found these defects. Fix them, then verify:\n{issues}"
        )
        title = f"Revision {round_}"
        prompt = EXECUTOR_PROMPT if self._state.plan else STAGE_EXECUTOR_PROMPT
        return StepResult(title, clip(await self._agent(executor, title, prompt, brief)))

    def _report(self) -> str:
        state = self._state
        if state.review is not None:
            return final_report(state.results, state.review)
        if state.results:
            return results_text(state.results)
        return state.outputs.get(self._order[-1], "")

    # -- context shared with each agent -----------------------------------------

    def _handoff(self, stage: Stage, *, skip: tuple[str, ...] = ()) -> str:
        """Results of the agents with an edge into `stage`, minus roles already in the brief."""
        parts = []
        for source, target in self._edges:
            upstream = self._stages[source]
            if target != stage.id or source not in self._state.outputs:
                continue
            if upstream.role in skip:
                continue
            output = clip(self._state.outputs[source])
            parts.append(f"From {upstream.name} ({upstream.role}):\n{output}")
        delegated = self._state.delegated.get(stage.id)
        if delegated:
            parts.append("Subtasks you already did for teammates:\n" + "\n".join(delegated))
        return "\n\nHand-off from earlier agents:\n" + "\n\n".join(parts) if parts else ""

    def _team_prompt(self, stage: Stage) -> str:
        if len(self._stages) == 1 or not self._delegation:
            return ""
        lines = []
        for node in self._order:
            other = self._stages[node]
            me = " (you)" if other.id == stage.id else ""
            job = f": {other.job}" if other.job else ""
            lines.append(f"- {other.name}{me}, {other.role}{job}")
        flow = " -> ".join(self._stages[node].name for node in self._order)
        text = f"\n\nYour team, in order ({flow}):\n" + "\n".join(lines)
        if stage.job:
            text += f"\n\nYour job in this team: {stage.job}"
        if self._targets(stage):
            text += (
                "\nYou may hand a well-defined subtask to a teammate after you with "
                "delegate_task; they reply with their result."
            )
        return text

    def _targets(self, stage: Stage) -> list[Stage]:
        if not self._delegation:
            return []
        below = descendants(stage.id, self._edges)
        return [self._stages[node] for node in self._order if node in below]

    def _delegate_tool(self, stage: Stage) -> Tool | None:
        targets = self._targets(stage)
        if not targets:
            return None
        by_name = {t.name.lower(): t for t in targets} | {t.id: t for t in targets}

        async def handler(_workspace: Workspace, args: dict[str, Any]) -> str:
            target = by_name.get(string_arg(args, "agent").strip().lower())
            subtask = string_arg(args, "task").strip()
            if target is None:
                names = ", ".join(t.name for t in targets)
                raise WorkspaceError(f"Unknown teammate. You can delegate to: {names}.")
            if not subtask:
                raise WorkspaceError("Describe the subtask in 'task'.")
            if self._state.delegations >= MAX_DELEGATIONS:
                raise WorkspaceError("Delegation limit reached for this run; do it yourself.")
            self._state.delegations += 1
            read_only = " (you cannot change files)" if target.role != "executor" else ""
            prompt = DELEGATED_PROMPT.format(
                role=ROLE_NAMES[target.role], by=stage.name, read_only=read_only
            )
            brief = f"Subtask from {stage.name}: {subtask}"
            result = clip(
                await self._agent(target, f"Help {stage.name}", prompt, brief, delegated_by=stage)
            )
            self._state.delegated.setdefault(target.id, []).append(f"- {subtask}: {result}")
            return result

        return Tool(
            name="delegate_task",
            description=(
                "Hand a well-defined subtask to a teammate who comes after you in the flow and "
                "get their result back. Use it to split work, not to avoid your own job."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "agent": {"type": "string", "enum": [t.name for t in targets]},
                    "task": {"type": "string", "description": "What they should do."},
                },
                "required": ["agent", "task"],
            },
            requires_approval=False,
            handler=handler,
        )

    async def _agent(
        self,
        stage: Stage,
        title: str,
        prompt: str,
        brief: str,
        *,
        delegated_by: Stage | None = None,
    ) -> str:
        member = stage.member
        instructions = (
            f"\n\nAdditional instructions:\n{member.instructions}" if member.instructions else ""
        )
        tools = list(member.tools_for(stage.role))
        delegate = None if delegated_by else self._delegate_tool(stage)
        if delegate is not None:
            tools.append(delegate)
        extra = {"delegated_by": delegated_by.id} if delegated_by else {}
        tag = {"agent": stage.role, "node": stage.id}
        await self._emit("agent.started", {**tag, "title": title, **member.info, **extra})
        before = self._meter.total
        loop = AgentLoop(
            member.provider,
            self._workspace,
            emit=self._emit,
            request_approval=self._request_approval,
            max_steps=member.max_steps,
            tools=tools,
            role_prompt=prompt + self._team_prompt(stage) + instructions,
            agent=stage.role,
            node=stage.id,
            meter=self._meter,
            permissions=member.permissions,
            decisions=member.decisions,
        )
        try:
            return await loop.run(brief)
        finally:
            used = self._meter.total
            await self._emit(
                "agent.finished",
                {
                    **tag,
                    "title": title,
                    "input_tokens": used.input_tokens - before.input_tokens,
                    "output_tokens": used.output_tokens - before.output_tokens,
                },
            )
