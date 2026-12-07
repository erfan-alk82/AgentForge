"""Team workflow (planner -> executor -> reviewer) with a role-aware scripted model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agentforge.agent.loop import Decision
from agentforge.agent.team import MAX_REVISIONS, Member, TeamWorkflow, extract_json, parse_plan
from agentforge.agent.workspace import Workspace
from agentforge.providers import AssistantTurn, Message, ToolCall, ToolSpec

PLAN = {"steps": [{"title": "Create file", "detail": "write a.txt"}, {"title": "Check it"}]}


def _role(messages: list[Message]) -> str:
    system = messages[0].content
    for role in ("PLANNER", "EXECUTOR", "REVIEWER"):
        if f"Role: {role}" in system:
            return role.lower()
    raise AssertionError("no role prompt")


class TeamModel:
    """Replies per role; records which tools each role was offered."""

    def __init__(self, reviews: list[dict[str, Any]], plan_text: str | None = None) -> None:
        self._reviews = list(reviews)
        self._plan_text = plan_text if plan_text is not None else json.dumps(PLAN)
        self.offered: dict[str, set[str]] = {}
        self.calls: list[str] = []

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        role = _role(messages)
        self.offered.setdefault(role, set()).update(t.name for t in tools)
        self.calls.append(role)
        has_tool_result = messages[-1].role == "tool"
        if role == "planner":
            return AssistantTurn(f"Here is the plan:\n```json\n{self._plan_text}\n```")
        if role == "executor":
            if (
                "Create file" in messages[1].content.split("Current step")[-1]
                and not has_tool_result
            ):
                call = ToolCall("w1", "write_file", {"path": "a.txt", "content": "hello"})
                return AssistantTurn("", (call,))
            return AssistantTurn("Step done and verified.")
        if not has_tool_result and "a.txt" not in self.calls[-2:]:
            # Reviewer tries to change something: must be refused without approval.
            call = ToolCall("r1", "write_file", {"path": "evil.txt", "content": "x"})
            self.calls.append("a.txt")
            return AssistantTurn("", (call,))
        return AssistantTurn(
            json.dumps(self._reviews.pop(0) if self._reviews else {"verdict": "approve"})
        )


async def _run(tmp_path: Path, model: TeamModel) -> tuple[str, list[tuple[str, dict]], list[str]]:
    events: list[tuple[str, dict]] = []
    approvals: list[str] = []

    async def emit(kind: str, data: dict[str, Any]) -> None:
        events.append((kind, data))

    async def approve(call: ToolCall) -> Decision:
        approvals.append(call.name)
        return Decision(True)

    workspace = Workspace(tmp_path, max_output_chars=5000, command_timeout_s=10)
    members = {role: Member(model, max_steps=5) for role in ("planner", "executor", "reviewer")}
    team = TeamWorkflow(members, workspace, emit=emit, request_approval=approve)
    return await team.run("Create a.txt with hello"), events, approvals


@pytest.mark.anyio
async def test_plans_executes_each_step_and_reviews(tmp_path: Path) -> None:
    model = TeamModel(reviews=[{"verdict": "approve", "summary": "Looks right."}])

    report, events, approvals = await _run(tmp_path, model)

    kinds = [k for k, _ in events if k.startswith(("plan.", "review.", "agent.started"))]
    assert kinds[:2] == ["agent.started", "plan.created"]
    assert kinds.count("plan.step_completed") == 2
    assert kinds[-1] == "review.completed"
    assert (tmp_path / "a.txt").read_text() == "hello"
    assert approvals == ["write_file"], "only the executor's write needed approval"
    assert not (tmp_path / "evil.txt").exists()
    assert "Approved by reviewer: Looks right." in report


@pytest.mark.anyio
async def test_planner_and_reviewer_only_get_read_only_tools(tmp_path: Path) -> None:
    model = TeamModel(reviews=[{"verdict": "approve"}])

    await _run(tmp_path, model)

    read_only = {"list_directory", "read_file", "find_files", "search_files"}
    assert model.offered["planner"] == read_only
    assert model.offered["reviewer"] == read_only
    assert {"write_file", "edit_file", "run_command"} <= model.offered["executor"]


@pytest.mark.anyio
async def test_events_are_tagged_with_the_acting_agent(tmp_path: Path) -> None:
    _, events, _ = await _run(tmp_path, TeamModel(reviews=[{"verdict": "approve"}]))

    tool_agents = {data["agent"] for kind, data in events if kind == "tool.call"}
    assert tool_agents == {"executor", "reviewer"}


@pytest.mark.anyio
async def test_revision_is_bounded(tmp_path: Path) -> None:
    always_revise = [{"verdict": "revise", "summary": "Still wrong.", "issues": ["fix x"]}] * 5
    model = TeamModel(reviews=always_revise)

    report, events, _ = await _run(tmp_path, model)

    reviews = [d for k, d in events if k == "review.completed"]
    assert len(reviews) == MAX_REVISIONS + 1
    assert "Reviewer still has concerns" in report and "- fix x" in report


@pytest.mark.anyio
async def test_unusable_plan_falls_back_to_a_single_step(tmp_path: Path) -> None:
    model = TeamModel(reviews=[{"verdict": "approve"}], plan_text="I would just do it.")

    _, events, _ = await _run(tmp_path, model)

    [plan] = [d for k, d in events if k == "plan.created"]
    assert plan["fallback"] is True and len(plan["steps"]) == 1


def test_extract_json_tolerates_prose_and_fences() -> None:
    text = 'Sure! {"not": "this"} then:\n```json\n{"steps": [{"title": "A"}]}\n```\nDone.'

    assert extract_json(text) == {"steps": [{"title": "A"}]}
    plan, fallback = parse_plan(text, "goal")
    assert not fallback and plan.steps[0].title == "A"


def test_plan_with_too_many_steps_falls_back() -> None:
    too_many = json.dumps({"steps": [{"title": str(i)} for i in range(20)]})

    plan, fallback = parse_plan(too_many, "goal")

    assert fallback and plan.steps[0].detail == "goal"
