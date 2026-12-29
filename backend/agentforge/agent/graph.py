"""Graph workflows: agents connected by hand-offs, with bounded delegation.

A workflow is a small directed acyclic graph. Each node is an agent with a job;
an edge A -> B means B starts after A and receives A's result. A node starts as
soon as every node with an edge into it has finished, so independent branches
run at the same time, up to `max_parallel` nodes at once (ADR 0012). With
`max_parallel=1` nodes run one at a time in topological order. Approvals from
parallel branches are queued and name the agent that asks. Role decides what a
node does with its turn:

- planner: writes a plan (JSON). Its first executor downstream runs it step by
  step (or the next executor in the flow when none is downstream).
- executor: does its job (or its planner's plan) with its tools.
- reviewer: checks all work so far and can send it back once to the executor
  before it in the flow.

Team runs save a checkpoint after every finished node and plan step, so a run
interrupted by a restart can resume where it was (ADR 0013): finished nodes
and steps are kept, the node that was working starts its turn again.

Every agent sees the whole team. When delegation is on, an agent may hand a
subtask to an agent downstream of it in the flow (`delegate_task`); delegated
agents cannot delegate further, and the number of delegations per run is
capped. Safety rules do not change: planners and reviewers stay read-only and
every write or command still needs the user's approval.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from agentforge.acceptance import REJECTED, SpecGate
from agentforge.agent.checks import VerificationError
from agentforge.agent.errors import WorkspaceError
from agentforge.agent.loop import AgentLoop, Emit, RequestApproval, UsageMeter
from agentforge.agent.policy import Oversight
from agentforge.agent.roles import (
    EXECUTOR_PROMPT,
    MAX_REVISIONS,
    PLANNER_PROMPT,
    REVIEWER_PROMPT,
    SPEC_REVIEWER_PROMPT,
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
from agentforge.agent.turns import TurnMemory
from agentforge.agent.workspace import Workspace
from agentforge.providers import Usage

MAX_STAGES = 8
MAX_DELEGATIONS = 6
ROLE_NAMES = {"planner": "PLANNER", "executor": "EXECUTOR", "reviewer": "REVIEWER"}

STAGE_EXECUTOR_PROMPT = """Role: EXECUTOR. Do your part of the goal, as described by your job
in the team. Results from earlier agents are in the brief; do not redo their work.
Verify your work. Finish with a short summary of what you changed and how you checked it."""

CHECKPOINT_VERSION = 1
Checkpoint = Callable[[dict[str, Any]], Awaitable[None]]
# The member who reviews at this node, chosen to differ from whoever did the work.
PickReviewer = Callable[[str], Awaitable[Member]]
AUTOMATIC_REJECTION = "Rejected automatically: acceptance tests were changed without permission."
UNUSABLE_REVIEW = "The reviewer's reply could not be read, so this is not a real review. "


class Outcomes(Protocol):
    """Told what became of the work, by the supervisor (projectmem.py records it)."""

    async def sent_back(self, review: Review) -> None: ...

    async def approved(self, review: Review) -> None: ...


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
    # Plans waiting for their executor, by the executor's node id.
    plans: dict[str, Plan] = field(default_factory=dict)
    review: Review | None = None
    last_executor: Stage | None = None
    delegated: dict[str, list[str]] = field(default_factory=dict)
    delegations: int = 0
    # Finished plan steps of executors still working through their plan.
    steps: dict[str, list[StepResult]] = field(default_factory=dict)

    def dump(self) -> dict[str, Any]:
        """JSON-ready copy for a checkpoint (later changes to the state do not leak in)."""
        return {
            "version": CHECKPOINT_VERSION,
            "outputs": dict(self.outputs),
            "results": [[r.title, r.summary] for r in self.results],
            "plan": self.plan.model_dump() if self.plan else None,
            "plans": {node: plan.model_dump() for node, plan in self.plans.items()},
            "review": self.review.model_dump() if self.review else None,
            "last_executor": self.last_executor.id if self.last_executor else None,
            "delegated": {node: list(done) for node, done in self.delegated.items()},
            "delegations": self.delegations,
            "steps": {
                node: [[r.title, r.summary] for r in done] for node, done in self.steps.items()
            },
        }

    @classmethod
    def load(cls, data: dict[str, Any], stages: dict[str, Stage]) -> _RunState:
        """Rebuild from `dump`; unknown or missing parts start empty."""
        if data.get("version") != CHECKPOINT_VERSION:
            return cls()

        def results(rows: list[list[str]]) -> list[StepResult]:
            return [StepResult(title, summary) for title, summary in rows]

        last = data.get("last_executor")
        return cls(
            outputs={k: v for k, v in data.get("outputs", {}).items() if k in stages},
            results=results(data.get("results", [])),
            plan=Plan.model_validate(data["plan"]) if data.get("plan") else None,
            plans={k: Plan.model_validate(v) for k, v in data.get("plans", {}).items()},
            review=Review.model_validate(data["review"]) if data.get("review") else None,
            last_executor=stages.get(last) if last else None,
            delegated=data.get("delegated", {}),
            delegations=int(data.get("delegations", 0)),
            steps={k: results(v) for k, v in data.get("steps", {}).items()},
        )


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


def ancestors(node: str, edges: Sequence[tuple[str, str]]) -> set[str]:
    return descendants(node, [(target, source) for source, target in edges])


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
        max_parallel: int = 1,
        checkpoint: Checkpoint | None = None,
        start_usage: Usage | None = None,
        oversight: Oversight | None = None,
        outcomes: Outcomes | None = None,
        gate: SpecGate | None = None,
        pick_reviewer: PickReviewer | None = None,
        turns: Callable[[str, str], TurnMemory] | None = None,
        should_pause: Callable[[], bool] | None = None,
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
        self._max_parallel = max(1, max_parallel)
        self._before = {node: {s for s, t in self._edges if t == node} for node in self._order}
        self._plan_owner = {
            stage.id: self._owner_of_plan(stage.id) for stage in stages if stage.role == "planner"
        }
        self._meter = UsageMeter()
        if start_usage is not None:  # tokens used before a resume
            self._meter.total = start_usage
        self._checkpoint = checkpoint
        self._outcomes = outcomes
        self._oversight = oversight
        self._gate = gate
        self._pick_reviewer = pick_reviewer
        self._turns = turns
        self._should_pause = should_pause
        self._saving = asyncio.Lock()
        self._state = _RunState()

    @property
    def usage(self) -> Usage:
        return self._meter.total

    async def run(self, task: str, resume: dict[str, Any] | None = None) -> str:
        """Run the workflow; `resume` is a saved checkpoint to continue from."""
        goal = f"{self._context}\n\nCurrent task: {task}" if self._context else task
        self._state = _RunState.load(resume, self._stages) if resume else _RunState()
        running: dict[str, asyncio.Task[str]] = {}
        try:
            while len(self._state.outputs) < len(self._order):
                for node in self._ready(running):
                    running[node] = asyncio.create_task(self._run_node(self._stages[node], goal))
                finished, _ = await asyncio.wait(
                    running.values(), return_when=asyncio.FIRST_COMPLETED
                )
                for node, job in list(running.items()):
                    if job in finished:
                        del running[node]
                        job.result()  # raises the branch's error; `finally` stops the others
        finally:
            for job in running.values():
                job.cancel()
            await asyncio.gather(*running.values(), return_exceptions=True)
        review = self._state.review
        if self._outcomes is not None and review is not None:
            if review.verdict == "approve" and not review.fallback:
                await self._outcomes.approved(review)
        if self._gate is not None and review is not None:
            # For an agreed spec a rejected task is not done: it goes back with the findings.
            if review.verdict == "revise" and review.issues:
                issues = "\n".join(f"- {issue}" for issue in review.issues)
                raise VerificationError(f"{REJECTED}\n{issues}")
        return self._report()

    async def _run_node(self, stage: Stage, goal: str) -> str:
        output = await self._run_stage(stage, goal)
        # Recorded with no await after the stage's own bookkeeping, so a checkpoint
        # never sees a finished plan without its node's output.
        self._state.outputs[stage.id] = output
        await self._save()
        return output

    async def _save(self) -> None:
        if self._checkpoint is None:
            return
        async with self._saving:  # parallel branches finish in any order; keep writes in order
            await self._checkpoint(self._state.dump())

    def _ready(self, running: dict[str, asyncio.Task[str]]) -> list[str]:
        """Nodes whose inputs are all done, in flow order, within the parallel limit."""
        free = self._max_parallel - len(running)
        ready = [
            node
            for node in self._order
            if node not in self._state.outputs
            and node not in running
            and self._before[node] <= self._state.outputs.keys()
        ]
        return ready[: max(0, free)]

    def _owner_of_plan(self, planner: str) -> str | None:
        """The executor that runs a planner's plan: its first executor downstream."""
        below = descendants(planner, self._edges)
        after = self._order[self._order.index(planner) + 1 :]
        for candidates in ([n for n in after if n in below], after):
            for node in candidates:
                if self._stages[node].role == "executor":
                    return node
        return None

    # -- stages ---------------------------------------------------------------

    async def _run_stage(self, stage: Stage, goal: str) -> str:
        if stage.role == "planner":
            return await self._plan(stage, goal)
        if stage.role == "reviewer":
            return await self._review_loop(stage, goal)
        plan = self._state.plans.get(stage.id)
        if plan is not None:
            output = await self._execute_plan(stage, goal, plan)
            # Kept until the plan is done, so a resume finds it.
            self._state.plans.pop(stage.id, None)
            self._state.steps.pop(stage.id, None)
            self._state.last_executor = stage
            return output
        brief = f"Goal: {goal}{self._handoff(stage)}"
        title = stage.job.splitlines()[0][:80] if stage.job else stage.name
        summary = clip(await self._agent(stage, title, STAGE_EXECUTOR_PROMPT, brief))
        self._state.results.append(StepResult(title, summary))
        self._state.last_executor = stage
        return summary

    async def _plan(self, stage: Stage, goal: str) -> str:
        text = await self._agent(stage, "Planning", PLANNER_PROMPT, goal + self._handoff(stage))
        plan, is_fallback = parse_plan(text, goal)
        await self._emit(
            "plan.created",
            {"steps": [s.model_dump() for s in plan.steps], "fallback": is_fallback},
        )
        self._state.plan = plan
        owner = self._plan_owner.get(stage.id)
        if owner is not None:
            self._state.plans[owner] = plan
        return plan_text(plan)

    async def _execute_plan(self, stage: Stage, goal: str, plan: Plan) -> str:
        done = list(self._state.steps.get(stage.id, []))  # steps finished before a resume
        for index, step in enumerate(plan.steps):
            if index < len(done):
                continue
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
            self._state.steps[stage.id] = list(done)
            await self._save()
        self._state.results.extend(done)
        return results_text(done)

    async def _review_loop(self, stage: Stage, goal: str) -> str:
        review = await self._review(stage, goal)
        for revision in range(1, MAX_REVISIONS + 1):
            executor = self._executor_before(stage)
            if review.verdict == "approve" or not review.issues or executor is None:
                break
            if self._outcomes is not None:
                await self._outcomes.sent_back(review)
            self._state.results.append(await self._revise(executor, goal, review, revision))
            review = await self._review(stage, goal)
        self._state.review = review
        return review.summary

    async def _review(self, stage: Stage, goal: str) -> Review:
        if self._gate is None:
            return await self._ask_reviewer(stage, goal)
        findings = await self._gate.violations()
        if findings:  # decided by code: no model is asked
            review = Review(verdict="revise", summary=AUTOMATIC_REJECTION, issues=findings)
            await self._emit("review.completed", {**review.model_dump(), "automatic": True})
            return review
        if self._pick_reviewer is not None:
            stage = replace(stage, member=await self._pick_reviewer(stage.id))
        return await self._ask_reviewer(stage, goal, await self._gate.material())

    async def _ask_reviewer(self, stage: Stage, goal: str, material: str | None = None) -> Review:
        """With `material` (spec and diff) the reviewer sees nothing else and has no tools."""
        plan = f"\n\nPlan:\n{plan_text(self._state.plan)}" if self._state.plan else ""
        brief = f"Goal: {goal}{plan}\n\nWork done:\n{results_text(self._state.results)}"
        handoff = self._handoff(stage, skip=("planner", "executor"))
        if material is None:
            text = await self._agent(stage, "Review", REVIEWER_PROMPT, brief + handoff)
        else:
            text = await self._agent(stage, "Review", SPEC_REVIEWER_PROMPT, material, alone=True)
        review = parse_review(text)
        if self._gate is not None and review.fallback:
            review = review.model_copy(update={"summary": UNUSABLE_REVIEW + review.summary})
        await self._emit("review.completed", review.model_dump())
        return review

    async def _revise(self, executor: Stage, goal: str, review: Review, round_: int) -> StepResult:
        issues = "\n".join(f"- {issue}" for issue in review.issues)
        plan = f"\n\nPlan:\n{plan_text(self._state.plan)}" if self._state.plan else ""
        brief = (
            f"Goal: {goal}{plan}\n\nWork done:\n{results_text(self._state.results)}"
            f"\n\nThe reviewer found these defects. Fix them, then verify:\n{issues}"
        )
        if self._gate is not None:
            brief += await self._gate.details()
        title = f"Revision {round_}"
        prompt = EXECUTOR_PROMPT if self._state.plan else STAGE_EXECUTOR_PROMPT
        return StepResult(title, clip(await self._agent(executor, title, prompt, brief)))

    def _executor_before(self, reviewer: Stage) -> Stage | None:
        """The executor a reviewer sends work back to: the last one before it in the flow."""
        upstream = ancestors(reviewer.id, self._edges)
        for node in reversed(self._order):
            stage = self._stages[node]
            if node in upstream and stage.role == "executor" and node in self._state.outputs:
                return stage
        return self._state.last_executor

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
        alone: bool = False,
    ) -> str:
        member = stage.member
        instructions = (
            f"\n\nAdditional instructions:\n{member.instructions}" if member.instructions else ""
        )
        tools = [] if alone else list(member.tools_for(stage.role))
        delegate = None if delegated_by or alone else self._delegate_tool(stage)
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
            role_prompt=prompt + ("" if alone else self._team_prompt(stage)) + instructions,
            agent=stage.role,
            node=stage.id,
            agent_name=stage.name,
            meter=self._meter,
            permissions=member.permissions,
            decisions=member.decisions,
            warnings=member.warnings,
            on_rejected=member.on_rejected,
            checks=member.checks,
            oversight=self._oversight,
            ladder=member.ladder,
            on_check=member.on_check,
            guard=member.guard,
            # A delegated subtask is part of its caller's turn and is not saved alone.
            should_pause=self._should_pause,
            memory=self._turns(stage.id, title) if self._turns and not delegated_by else None,
        )
        finished = False
        try:
            output = await loop.run(brief)
            finished = True
            return output
        finally:
            used = self._meter.total
            await self._emit(
                "agent.finished",
                {
                    **tag,
                    "title": title,
                    "input_tokens": used.input_tokens - before.input_tokens,
                    "output_tokens": used.output_tokens - before.output_tokens,
                    **({} if finished else {"failed": True}),
                },
            )
