"""Workflows: named graphs of agents with a job per node.

A workflow is configuration: which agents work, what each one's job is, and
who hands off to whom (edges). The runner is agent/graph.py. One workflow is
the default for team tasks; the first one is created from the classic team.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from agentforge.agent.graph import MAX_STAGES, topological_order
from agentforge.agents_service import AgentService, Lineup
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.identity import scoped_key
from agentforge.models import WorkflowEdge, WorkflowNode, WorkflowRecord, utcnow
from agentforge.storage_contract import StorageBackend

DEFAULT_SETTING = "default_workflow"
DEFAULT_NAME = "Plan, build, review"
NODE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
# Canvas layout of the seeded workflow: left to right.
SEED_X, SEED_Y, SEED_GAP = 24.0, 24.0, 300.0
SEED_JOBS = {
    "planner": "Break the task into small, verifiable steps.",
    "executor": "Carry out the plan, one step at a time, and verify each change.",
    "reviewer": "Check the result against the task and send back real defects.",
}


@dataclass(frozen=True)
class WorkflowInput:
    name: str
    description: str
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]
    delegation: bool = True


def check_graph(nodes: list[WorkflowNode], edges: list[WorkflowEdge]) -> None:
    """The shape a workflow must have, whoever its agents are."""
    if not 1 <= len(nodes) <= MAX_STAGES:
        raise AppError("workflow_size", f"A workflow needs 1 to {MAX_STAGES} agents.")
    ids = [node.id for node in nodes]
    if len(set(ids)) != len(ids) or not all(NODE_ID.match(i) for i in ids):
        raise AppError("workflow_nodes", "Each step needs a unique, simple id.")
    pairs = [(e.source, e.target) for e in edges]
    if any(a == b for a, b in pairs) or len(set(pairs)) != len(pairs):
        raise AppError("workflow_edges", "Connections must be unique and join two steps.")
    try:
        topological_order(ids, pairs)
    except ValueError as exc:
        message = (
            "Connections cannot form a loop."
            if "cycle" in str(exc)
            else "A connection refers to a missing step."
        )
        raise AppError("workflow_edges", message) from exc


class WorkflowService:
    def __init__(self, storage: StorageBackend, agents: AgentService) -> None:
        self._storage = storage
        self._agents = agents

    async def ensure_default(self) -> None:
        if await self._storage.list_workflows():
            return
        team = await self._agents.get_team()
        roles = [role for role in ("planner", "executor", "reviewer") if role in team]
        if not roles:
            return
        nodes = [
            WorkflowNode(
                id=role, agent_id=team[role], job=SEED_JOBS[role], x=SEED_X + i * SEED_GAP, y=SEED_Y
            )
            for i, role in enumerate(roles)
        ]
        edges = [WorkflowEdge(source=a, target=b) for a, b in zip(roles, roles[1:], strict=False)]
        created = await self.create(
            WorkflowInput(DEFAULT_NAME, "The classic team.", nodes, edges, delegation=True)
        )
        await self._storage.set_setting(scoped_key(DEFAULT_SETTING), created.id)

    async def list(self) -> list[WorkflowRecord]:
        return await self._storage.list_workflows()

    async def get(self, workflow_id: str) -> WorkflowRecord:
        workflow = await self._storage.get_workflow(workflow_id)
        if workflow is None:
            raise NotFoundError("workflow_not_found", "Workflow not found.")
        return workflow

    async def default_id(self) -> str | None:
        workflows = await self.list()
        stored = await self._storage.get_setting(scoped_key(DEFAULT_SETTING))
        if any(w.id == stored for w in workflows):
            return str(stored)
        return workflows[0].id if workflows else None

    async def set_default(self, workflow_id: str) -> None:
        await self.get(workflow_id)
        await self._storage.set_setting(scoped_key(DEFAULT_SETTING), workflow_id)

    async def create(self, data: WorkflowInput) -> WorkflowRecord:
        await self._validate(data)
        now = utcnow()
        record = WorkflowRecord(
            id=uuid.uuid4().hex,
            name=data.name,
            description=data.description,
            nodes=data.nodes,
            edges=data.edges,
            delegation=data.delegation,
            created_at=now,
            updated_at=now,
        )
        return await self._storage.save_workflow(record)

    async def update(self, workflow_id: str, data: WorkflowInput) -> WorkflowRecord:
        current = await self.get(workflow_id)
        await self._validate(data)
        record = current.model_copy(
            update={
                "name": data.name,
                "description": data.description,
                "nodes": data.nodes,
                "edges": data.edges,
                "delegation": data.delegation,
                "updated_at": utcnow(),
            }
        )
        return await self._storage.save_workflow(record)

    async def delete(self, workflow_id: str) -> None:
        await self.get(workflow_id)
        if await self.default_id() == workflow_id and len(await self.list()) > 1:
            raise ConflictError(
                "workflow_is_default", "This is the default workflow. Choose another default first."
            )
        await self._storage.delete_workflow(workflow_id)

    async def resolve(self, workflow_id: str | None, default_provider_id: str) -> Lineup | None:
        """The lineup for a team run; None when there is no workflow at all."""
        chosen = workflow_id or await self.default_id()
        if chosen is None:
            return None
        workflow = await self.get(chosen)
        assignments = []
        for node in workflow.nodes:
            agent = await self._agents.get(node.agent_id)
            assignments.append(
                await self._agents.assign(
                    agent.role.value, agent, default_provider_id, node_id=node.id, job=node.job
                )
            )
        return Lineup(
            assignments,
            edges=[(e.source, e.target) for e in workflow.edges],
            delegation=workflow.delegation,
            workflow_id=workflow.id,
            workflow_name=workflow.name,
        )

    async def _validate(self, data: WorkflowInput) -> None:
        check_graph(data.nodes, data.edges)
        for node in data.nodes:
            await self._agents.get(node.agent_id)
