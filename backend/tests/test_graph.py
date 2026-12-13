"""Graph workflows: order, hand-offs, delegation and its limits."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from agentforge.agent.graph import (
    MAX_DELEGATIONS,
    GraphWorkflow,
    Stage,
    descendants,
    topological_order,
)
from agentforge.agent.loop import Decision
from agentforge.agent.roles import Member
from agentforge.agent.workspace import Workspace
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec


class ScriptedModel:
    """Each agent (found by its brief or prompt) gets its own reply function."""

    def __init__(self, replies: dict[str, Any]) -> None:
        self._replies = replies
        self.seen: list[tuple[str, str, list[str]]] = []

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        system = messages[0].content
        who = next(name for name in self._replies if f"[{name}]" in system)
        self.seen.append((who, messages[1].content, [t.name for t in tools]))
        return self._replies[who](messages, tools)


def _stage(node: str, role: str, name: str, model: Any, job: str = "", steps: int = 4) -> Stage:
    # The bracketed tag lets the scripted model tell agents apart.
    member = Member(model, instructions=f"[{name}]", max_steps=steps)
    return Stage(id=node, role=role, name=name, member=member, job=job)


async def _run(
    tmp_path: Path, stages: list[Stage], edges: list[tuple[str, str]], **kw: Any
) -> tuple[str, list[tuple[str, dict[str, Any]]]]:
    events: list[tuple[str, dict[str, Any]]] = []

    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append((kind, data))

    async def approve(_call: ToolCall) -> Decision:
        return Decision(True)

    workspace = Workspace(tmp_path, max_output_chars=5000, command_timeout_s=10)
    flow = GraphWorkflow(stages, edges, workspace, emit=emit, request_approval=approve, **kw)
    return await flow.run("Ship it"), events


def _says(text: str) -> Any:
    return lambda _messages, _tools: AssistantTurn(text)


def test_topological_order_is_stable_and_rejects_cycles() -> None:
    assert topological_order(["a", "b", "c"], [("c", "b")]) == ["a", "c", "b"]
    with pytest.raises(ValueError, match="cycle"):
        topological_order(["a", "b"], [("a", "b"), ("b", "a")])
    assert descendants("a", [("a", "b"), ("b", "c"), ("x", "a")]) == {"b", "c"}


@pytest.mark.anyio
async def test_agents_run_in_flow_order_and_receive_hand_offs(tmp_path: Path) -> None:
    model = ScriptedModel(
        {"Researcher": _says("Found: use sqlite."), "Writer": _says("Wrote the doc.")}
    )
    stages = [
        _stage("write", "executor", "Writer", model, job="Write docs"),
        _stage("research", "executor", "Researcher", model, job="Find facts"),
    ]

    report, events = await _run(tmp_path, stages, [("research", "write")])

    order = [d["node"] for k, d in events if k == "agent.started"]
    assert order == ["research", "write"], "edges decide the order, not list position"
    writer_brief = next(brief for who, brief, _ in model.seen if who == "Writer")
    assert "From Researcher (executor):\nFound: use sqlite." in writer_brief
    assert "Wrote the doc." in report


@pytest.mark.anyio
async def test_every_agent_sees_the_team_and_its_job(tmp_path: Path) -> None:
    prompts: dict[str, str] = {}

    def capture(name: str) -> Any:
        def reply(messages: list[Message], _tools: list[ToolSpec]) -> AssistantTurn:
            prompts[name] = messages[0].content
            return AssistantTurn("ok")

        return reply

    model = ScriptedModel({"Alpha": capture("Alpha"), "Beta": capture("Beta")})
    stages = [
        _stage("a", "executor", "Alpha", model, job="Build the API"),
        _stage("b", "executor", "Beta", model, job="Write tests"),
    ]

    await _run(tmp_path, stages, [("a", "b")])

    assert "Alpha (you), executor: Build the API" in prompts["Alpha"]
    assert "Beta, executor: Write tests" in prompts["Alpha"]
    assert "Your job in this team: Write tests" in prompts["Beta"]


@pytest.mark.anyio
async def test_delegation_goes_downstream_only_and_is_not_nested(tmp_path: Path) -> None:
    def lead(messages: list[Message], _tools: list[ToolSpec]) -> AssistantTurn:
        if messages[-1].role == "tool":
            return AssistantTurn(f"Lead done; helper said: {messages[-1].content}")
        call = ToolCall("d1", "delegate_task", {"agent": "Helper", "task": "count files"})
        return AssistantTurn("", (call,))

    model = ScriptedModel({"Lead": lead, "Helper": _says("3 files")})
    stages = [
        _stage("lead", "executor", "Lead", model),
        _stage("help", "executor", "Helper", model),
    ]

    report, events = await _run(tmp_path, stages, [("lead", "help")])

    offered = {who: tools for who, _, tools in model.seen}
    assert "delegate_task" in offered["Lead"]
    assert "delegate_task" not in offered["Helper"], "the last agent has nobody downstream"
    delegated = [d for k, d in events if k == "agent.started" and d.get("delegated_by")]
    assert delegated and delegated[0]["delegated_by"] == "lead"
    helper_stage_brief = [brief for who, brief, _ in model.seen if who == "Helper"][-1]
    assert "Subtasks you already did for teammates" in helper_stage_brief
    assert "3 files" in report


@pytest.mark.anyio
async def test_delegation_is_capped_and_off_when_disabled(tmp_path: Path) -> None:
    def greedy(messages: list[Message], _tools: list[ToolSpec]) -> AssistantTurn:
        done = sum(1 for m in messages if m.role == "tool")
        if done > MAX_DELEGATIONS:
            return AssistantTurn("stopping")
        call = ToolCall(f"d{done}", "delegate_task", {"agent": "Helper", "task": "x"})
        return AssistantTurn("", (call,))

    model = ScriptedModel({"Lead": greedy, "Helper": _says("ok")})
    stages = [
        _stage("lead", "executor", "Lead", model, steps=20),
        _stage("help", "executor", "Helper", model),
    ]

    _, events = await _run(tmp_path, stages, [("lead", "help")])
    results = [d for k, d in events if k == "tool.result" and d["tool"] == "delegate_task"]
    assert sum(d["ok"] for d in results) == MAX_DELEGATIONS
    assert "limit" in results[-1]["output"]

    quiet = ScriptedModel({"Lead": _says("solo"), "Helper": _says("ok")})
    off = [_stage("lead", "executor", "Lead", quiet), _stage("h", "executor", "Helper", quiet)]
    await _run(tmp_path, off, [("lead", "h")], delegation=False)
    assert all("delegate_task" not in tools for _, _, tools in quiet.seen)


@pytest.mark.anyio
async def test_reviewer_sends_work_back_to_the_last_executor(tmp_path: Path) -> None:
    reviews = iter(['{"verdict": "revise", "issues": ["fix it"]}', '{"verdict": "approve"}'])
    model = ScriptedModel(
        {"Builder": _says("built"), "Checker": lambda _m, _t: AssistantTurn(next(reviews))}
    )
    stages = [_stage("b", "executor", "Builder", model), _stage("c", "reviewer", "Checker", model)]

    report, events = await _run(tmp_path, stages, [("b", "c")])

    titles = [d["title"] for k, d in events if k == "agent.started"]
    assert titles == ["Builder", "Review", "Revision 1", "Review"]
    assert "Approved by reviewer" in report
    checker_tools = {t for who, _, tools in model.seen if who == "Checker" for t in tools}
    assert not checker_tools & {"write_file", "edit_file", "run_command"}


# -- parallel branches (ADR 0012) ---------------------------------------------------


class GatedModel:
    """Replies only once `expected` agents are waiting at the same time, then all at once.

    With branches run one after another, the gate never opens and the test times out.
    """

    def __init__(self, names: list[str], expected: int) -> None:
        self._names = names
        self._expected = expected
        self.waiting = 0
        self.peak = 0
        self.order: list[str] = []
        self._open = asyncio.Event()

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        who = next(name for name in self._names if f"[{name}]" in messages[0].content)
        self.order.append(who)
        self.waiting += 1
        self.peak = max(self.peak, self.waiting)
        if self.waiting >= self._expected:
            self._open.set()
        await asyncio.wait_for(self._open.wait(), timeout=2)
        self.waiting -= 1
        return AssistantTurn(f"{who} done.")


@pytest.mark.anyio
async def test_independent_branches_run_at_the_same_time(tmp_path: Path) -> None:
    model = GatedModel(["Front", "Back"], expected=2)
    stages = [
        _stage("front", "executor", "Front", model),
        _stage("back", "executor", "Back", model),
    ]

    report, events = await _run(tmp_path, stages, [], max_parallel=3)

    assert model.peak == 2  # both were waiting on the model at once
    assert "Front done." in report and "Back done." in report
    started = [d["agent_name"] for k, d in events if k == "step.started"]
    assert sorted(started) == ["Back", "Front"]  # events name the agent


@pytest.mark.anyio
async def test_parallel_limit_of_one_keeps_branches_in_order(tmp_path: Path) -> None:
    model = ScriptedModel({"Front": _says("Front done."), "Back": _says("Back done.")})
    stages = [
        _stage("front", "executor", "Front", model),
        _stage("back", "executor", "Back", model),
    ]

    await _run(tmp_path, stages, [], max_parallel=1)

    assert [who for who, _, _ in model.seen] == ["Front", "Back"]


@pytest.mark.anyio
async def test_a_join_waits_for_every_branch_and_reviews_go_to_the_upstream_executor(
    tmp_path: Path,
) -> None:
    reviews = iter(
        [
            '{"verdict": "revise", "summary": "Fix B", "issues": ["B is wrong"]}',
            '{"verdict": "approve", "summary": "Good", "issues": []}',
        ]
    )
    model = ScriptedModel(
        {
            "A": _says("A built."),
            "B": _says("B built."),
            "Rev": lambda _m, _t: AssistantTurn(next(reviews)),
        }
    )
    stages = [
        _stage("a", "executor", "A", model),
        _stage("b", "executor", "B", model),
        _stage("r", "reviewer", "Rev", model),
    ]

    report, _ = await _run(tmp_path, stages, [("a", "r"), ("b", "r")], max_parallel=3)

    who = [w for w, _, _ in model.seen]
    assert who.index("Rev") > max(who.index("A"), who.index("B"))  # the join waited
    first_review = next(brief for w, brief, _ in model.seen if w == "Rev")
    assert "A built." in first_review and "B built." in first_review
    # The revision goes to the last executor before the reviewer in the flow (B).
    assert who[who.index("Rev") + 1] == "B" and "Good" in report


@pytest.mark.anyio
async def test_a_failing_branch_stops_the_others(tmp_path: Path) -> None:
    gate = asyncio.Event()

    def boom(_m: Any, _t: Any) -> AssistantTurn:
        raise RuntimeError("model down")

    class SlowThenBoom(ScriptedModel):
        async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
            if "[Slow]" in messages[0].content:
                await gate.wait()  # never set: only cancellation ends it
            return await super().chat(messages, tools)

    model = SlowThenBoom({"Slow": _says("never"), "Bad": boom})
    stages = [_stage("slow", "executor", "Slow", model), _stage("bad", "executor", "Bad", model)]

    with pytest.raises(RuntimeError, match="model down"):
        await asyncio.wait_for(_run(tmp_path, stages, [], max_parallel=2), timeout=2)


@pytest.mark.anyio
async def test_a_plan_goes_to_the_planners_own_executor(tmp_path: Path) -> None:
    plan = '{"steps": [{"title": "Make API", "detail": "do it"}]}'
    model = ScriptedModel(
        {"Plan": _says(plan), "Api": _says("API made."), "Docs": _says("Docs written.")}
    )
    stages = [
        _stage("docs", "executor", "Docs", model),
        _stage("plan", "planner", "Plan", model),
        _stage("api", "executor", "Api", model),
    ]

    await _run(tmp_path, stages, [("plan", "api")], max_parallel=3)

    api_brief = next(brief for w, brief, _ in model.seen if w == "Api")
    docs_brief = next(brief for w, brief, _ in model.seen if w == "Docs")
    assert "Current step 1: Make API" in api_brief
    assert "Current step" not in docs_brief
