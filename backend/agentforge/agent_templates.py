"""Ready-made agent templates users add in one click.

A template is only configuration for a normal agent profile: role, instructions,
tools, a step limit and suggested skills. Adding one creates an agent the user can
edit like any other. Safety does not come from templates: planners and reviewers
stay read-only, and every write or command still needs approval (agent/loop.py).

Suggested skills are names from the skill catalogue. Adding a template attaches
the ones already installed and reports the rest, so the user can install them.
"""

from __future__ import annotations

from dataclasses import dataclass

from agentforge.agents_service import AgentInput, AgentService
from agentforge.errors import NotFoundError
from agentforge.models import AgentRecord, AgentRole
from agentforge.storage_contract import StorageBackend

READ = ("list_directory", "read_file", "find_files", "search_files")
GITHUB_READ = (
    "github_repo_info",
    "github_list_issues",
    "github_get_issue",
    "github_list_pull_requests",
)
WRITE = ("write_file", "edit_file")
RUN = ("run_command",)


@dataclass(frozen=True)
class AgentTemplate:
    key: str
    name: str
    role: AgentRole
    description: str
    instructions: str
    tools: tuple[str, ...]
    max_steps: int
    suggested_skills: tuple[str, ...] = ()


TEMPLATES: tuple[AgentTemplate, ...] = (
    AgentTemplate(
        key="researcher",
        name="Researcher",
        role=AgentRole.EXECUTOR,
        description="Reads the code, docs and issues and reports findings. Changes nothing.",
        instructions=(
            "You research; you do not change anything. Read the relevant code, docs and issues, "
            "then answer with what you found, where (file paths and line numbers or issue "
            "links), and what is still uncertain. Separate facts you verified from guesses. "
            "Prefer a short, sourced answer over a long one."
        ),
        tools=READ + GITHUB_READ,
        max_steps=30,
        suggested_skills=("deep-research", "search-first"),
    ),
    AgentTemplate(
        key="fullstack",
        name="Full-stack developer",
        role=AgentRole.EXECUTOR,
        description="Builds features across frontend and backend, with tests.",
        instructions=(
            "Implement the change end to end: read the existing code and conventions first, "
            "keep the change small, update the API, UI and tests together, and run the "
            "project's tests before you finish. Don't add a dependency without saying why. "
            "Finish with a summary of changed files and how you verified them."
        ),
        tools=READ + WRITE + RUN,
        max_steps=40,
        suggested_skills=("frontend-patterns", "backend-patterns", "api-design"),
    ),
    AgentTemplate(
        key="test-writer",
        name="Test writer",
        role=AgentRole.EXECUTOR,
        description="Adds missing tests for existing behaviour and runs them.",
        instructions=(
            "Write tests for behaviour that is not covered yet; don't change production code "
            "unless a test reveals a bug, and then say so instead of hiding it. Follow the "
            "project's test framework and naming. Test behaviour, not implementation details. "
            "Run the tests you wrote and report which pass and which fail."
        ),
        tools=READ + WRITE + RUN,
        max_steps=30,
        suggested_skills=("tdd-workflow", "e2e-testing"),
    ),
    AgentTemplate(
        key="docs-writer",
        name="Docs writer",
        role=AgentRole.EXECUTOR,
        description="Keeps README, guides and changelog in step with the code.",
        instructions=(
            "Write and update documentation only. Read the code to check that every statement "
            "is true; never document behaviour you have not seen in the code. Use short "
            "sentences, concrete examples and the project's existing doc style. Don't change "
            "source code."
        ),
        tools=READ + WRITE,
        max_steps=25,
        suggested_skills=("docs-governance",),
    ),
    AgentTemplate(
        key="security-reviewer",
        name="Security reviewer",
        role=AgentRole.REVIEWER,
        description="Reviews changes for vulnerabilities and unsafe defaults. Read-only.",
        instructions=(
            "Review for security: secrets in code, injection, path traversal, unsafe command "
            "execution, missing input validation, missing authorization, unsafe defaults and "
            "risky dependencies. For each finding give the file and line, why it matters, "
            "and a concrete fix. Rank findings by severity and say when you found nothing."
        ),
        tools=READ,
        max_steps=25,
        suggested_skills=("security-review",),
    ),
    AgentTemplate(
        key="product-owner",
        name="Product owner",
        role=AgentRole.PLANNER,
        description="Leads a project: clarifies, specifies, plans and accepts. Changes nothing.",
        instructions=(
            "You own the product for this project. Understand what the request is for before "
            "how to build it. Say what is out of scope, write acceptance criteria that can be "
            "checked, prefer a small prototype over a long design, and give each worker a "
            "step with a clear result. At the end, accept only work that meets the criteria, "
            "and report to the owner what was built, what you assumed and what is still open. "
            "You never change files yourself."
        ),
        tools=READ + GITHUB_READ,
        max_steps=30,
    ),
)

TEMPLATES_BY_KEY = {template.key: template for template in TEMPLATES}


@dataclass(frozen=True)
class AddedTemplate:
    agent: AgentRecord
    attached_skills: list[str]
    missing_skills: list[str]


def get_template(key: str) -> AgentTemplate:
    template = TEMPLATES_BY_KEY.get(key)
    if template is None:
        raise NotFoundError("template_not_found", "Agent template not found.")
    return template


async def add_template(agents: AgentService, storage: StorageBackend, key: str) -> AddedTemplate:
    """Create an agent from a template, with installed suggested skills attached."""
    template = get_template(key)
    installed = {skill.name: skill.id for skill in await storage.list_skills()}
    attached = [name for name in template.suggested_skills if name in installed]
    missing = [name for name in template.suggested_skills if name not in installed]
    taken = {agent.name for agent in await agents.list()}
    agent = await agents.create(
        AgentInput(
            name=_free_name(template.name, taken),
            role=template.role,
            provider_id=None,
            instructions=template.instructions,
            tools=list(template.tools),
            max_steps=template.max_steps,
            description=template.description,
            skills=[installed[name] for name in attached],
        )
    )
    return AddedTemplate(agent, attached, missing)


def _free_name(name: str, taken: set[str]) -> str:
    """ "Test writer", then "Test writer 2", "Test writer 3", …"""
    if name not in taken:
        return name
    number = 2
    while f"{name} {number}" in taken:
        number += 1
    return f"{name} {number}"
