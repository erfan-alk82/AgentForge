"""Ready-made agent templates: listing, adding in one click, skills and names."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent_templates import TEMPLATES, _free_name
from agentforge.models import AgentRole


def test_templates_use_known_tools_and_safe_roles() -> None:
    keys = [t.key for t in TEMPLATES]
    assert keys == [
        "researcher",
        "fullstack",
        "test-writer",
        "docs-writer",
        "security-reviewer",
        "product-owner",
    ]
    for template in TEMPLATES:
        assert set(template.tools) <= TOOLS_BY_NAME.keys(), template.key
        assert template.instructions and template.description
        assert 1 <= template.max_steps <= 100
    by_key = {t.key: t for t in TEMPLATES}
    # Read-only templates carry no tool that needs approval.
    for key in ("researcher", "security-reviewer"):
        assert not any(TOOLS_BY_NAME[name].requires_approval for name in by_key[key].tools)
    assert by_key["security-reviewer"].role is AgentRole.REVIEWER
    assert "run_command" not in by_key["docs-writer"].tools


def test_list_templates(client: TestClient) -> None:
    body = client.get("/api/v1/agents/templates").json()
    read_only = {t["key"]: t["read_only"] for t in body}
    assert read_only == {
        "researcher": True,
        "fullstack": False,
        "test-writer": False,
        "docs-writer": False,
        "security-reviewer": True,
        "product-owner": True,
    }
    assert body[0]["suggested_skills"]


def test_add_template_attaches_installed_skills_and_reports_missing(client: TestClient) -> None:
    skill = client.post(
        "/api/v1/skills",
        json={"name": "security-review", "description": "Checklist.", "body": "# Review"},
    ).json()

    response = client.post("/api/v1/agents/templates/security-reviewer")

    assert response.status_code == 201
    added = response.json()
    assert added["agent"]["name"] == "Security reviewer"
    assert added["agent"]["role"] == "reviewer"
    assert added["agent"]["skills"] == [skill["id"]]
    assert added["attached_skills"] == ["security-review"]
    assert added["missing_skills"] == []
    agents = client.get("/api/v1/agents").json()
    assert any(a["id"] == added["agent"]["id"] for a in agents)

    other = client.post("/api/v1/agents/templates/researcher").json()
    assert other["agent"]["skills"] == []
    assert other["missing_skills"] == ["deep-research", "search-first"]


def test_adding_twice_numbers_the_name_and_unknown_is_404(client: TestClient) -> None:
    first = client.post("/api/v1/agents/templates/test-writer").json()["agent"]
    second = client.post("/api/v1/agents/templates/test-writer").json()["agent"]
    assert (first["name"], second["name"]) == ("Test writer", "Test writer 2")
    assert first["id"] != second["id"]

    missing = client.post("/api/v1/agents/templates/nope")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "template_not_found"


def test_free_name() -> None:
    assert _free_name("Docs writer", set()) == "Docs writer"
    assert _free_name("Docs writer", {"Docs writer", "Docs writer 2"}) == "Docs writer 3"
