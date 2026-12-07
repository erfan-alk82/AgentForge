"""The classic team: planner -> executor (per step) -> reviewer, with one bounded revision.

It is the simplest graph workflow (see agent/graph.py): three agents in a line,
without delegation. Role prompts, members and parsers live in agent/roles.py
and are re-exported here for existing imports.
"""

from __future__ import annotations

from agentforge.agent.graph import GraphWorkflow, Stage
from agentforge.agent.loop import Emit, RequestApproval
from agentforge.agent.roles import (
    MAX_REVISIONS,
    TEAM_ROLES,
    Member,
    extract_json,
    parse_plan,
    parse_review,
)
from agentforge.agent.workspace import Workspace

__all__ = [
    "MAX_REVISIONS",
    "Member",
    "TeamWorkflow",
    "extract_json",
    "parse_plan",
    "parse_review",
]

LINE = (("planner", "executor"), ("executor", "reviewer"))


class TeamWorkflow(GraphWorkflow):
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
        stages = [
            Stage(id=role, role=role, name=role.title(), member=members[role])
            for role in TEAM_ROLES
        ]
        super().__init__(
            stages,
            LINE,
            workspace,
            emit=emit,
            request_approval=request_approval,
            context=context,
            delegation=False,
        )
