"""Projects and roles (#70): what each role may do, and that projects don't see each other."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentforge import __main__ as cli
from agentforge.app import create_app
from agentforge.config import Settings
from agentforge.identity import ProjectScope
from agentforge.projects import required_role

PASSWORD = "correct horse battery"
PROVIDER = {
    "name": "local",
    "kind": "openai_compatible",
    "base_url": "http://127.0.0.1:9/v1",
    "model": "m",
}


@dataclass
class Server:
    client: TestClient
    tokens: dict[str, str]
    project: str
    folder: Path

    def call(self, who: str, method: str, path: str, project: str = "", **kwargs):
        headers = {"Authorization": f"Bearer {self.tokens[who]}"}
        if project:
            headers["X-AgentForge-Project"] = project
        return self.client.request(method, path, headers=headers, **kwargs)


@pytest.fixture
def server(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Server]:
    """An administrator, and in project `Apollo` an owner, a member and a viewer."""
    users = replace(settings, auth_mode="users")
    monkeypatch.setattr(cli.Settings, "from_env", classmethod(lambda cls: users))
    monkeypatch.setattr(cli, "_new_password", lambda: PASSWORD)
    for name in ("ada", "olga", "max", "vic"):
        flags = ["--admin"] if name == "ada" else []
        assert cli.main(["users", "add", name, *flags]) == 0
    with TestClient(create_app(users)) as client:
        tokens = {}
        for name in ("ada", "olga", "max", "vic"):
            reply = client.post("/api/v1/auth/login", json={"name": name, "password": PASSWORD})
            tokens[name] = reply.json()["token"]
        client.cookies.clear()
        server = Server(client, tokens, "", tmp_path / "apollo")
        created = server.call("ada", "POST", "/api/v1/projects", json={"name": "Apollo"})
        server.project = created.json()["id"]
        for name, role in (("olga", "owner"), ("max", "member"), ("vic", "viewer")):
            added = server.call(
                "ada",
                "PUT",
                f"/api/v1/projects/{server.project}/members",
                json={"name": name, "role": role},
            )
            assert added.status_code == 200
        yield server


def test_a_member_sees_only_their_project(server: Server) -> None:
    projects = server.call("max", "GET", "/api/v1/projects").json()
    elsewhere = server.call("max", "GET", "/api/v1/runs", project="default")

    assert [p["name"] for p in projects] == ["Apollo"]
    assert elsewhere.status_code == 403
    assert elsewhere.json()["error"]["code"] == "project_forbidden"


def test_data_stays_in_its_project(server: Server) -> None:
    provider = server.call("max", "POST", "/api/v1/providers", json=PROVIDER).json()
    chat = server.call("max", "POST", "/api/v1/chats", json={"provider_id": provider["id"]}).json()

    # A teammate's chat is private until the owner shares transcripts (ADR 0020).
    assert server.call("vic", "GET", "/api/v1/chats").json() == []
    share = {"share_transcripts": True}
    url = f"/api/v1/projects/{server.project}"
    assert server.call("olga", "PATCH", url, json=share).status_code == 200
    assert [c["id"] for c in server.call("vic", "GET", "/api/v1/chats").json()] == [chat["id"]]
    assert server.call("ada", "GET", "/api/v1/chats", project="default").json() == []
    other = server.call("ada", "GET", f"/api/v1/chats/{chat['id']}", project="default")
    assert other.status_code == 404
    gone = server.call("ada", "DELETE", f"/api/v1/chats/{chat['id']}", project="default")
    assert gone.status_code == 404
    assert server.call("max", "GET", f"/api/v1/chats/{chat['id']}").status_code == 200


@pytest.mark.parametrize(
    ("who", "method", "path", "body"),
    [
        ("vic", "POST", "/api/v1/runs", {}),
        ("vic", "POST", "/api/v1/approvals/x", {}),
        ("max", "PUT", "/api/v1/settings/permissions", {}),
        ("vic", "POST", "/api/v1/providers", {}),
        ("max", "POST", "/api/v1/agents", {}),
        ("olga", "POST", "/api/v1/workspaces", {}),
        ("olga", "GET", "/api/v1/workspaces/browse", None),
        ("olga", "POST", "/api/v1/mcp/servers", {}),
        ("olga", "POST", "/api/v1/projects", {"name": "Zeus"}),
        ("max", "GET", "/api/v1/audit", None),
    ],
)
def test_operations_above_your_role_are_denied(
    server: Server, who: str, method: str, path: str, body: dict[str, str] | None
) -> None:
    reply = server.call(who, method, path, json=body)

    assert reply.status_code == 403, reply.text
    assert reply.json()["error"]["code"] == "forbidden"


def test_only_an_owner_changes_members(server: Server) -> None:
    url = f"/api/v1/projects/{server.project}/members"
    change = {"name": "vic", "role": "owner"}

    assert server.call("max", "PUT", url, json=change).status_code == 403
    assert server.call("olga", "PUT", url, json=change).status_code == 200


def test_a_member_runs_only_in_the_projects_workspaces(server: Server, tmp_path: Path) -> None:
    provider = server.call("ada", "POST", "/api/v1/providers", json=PROVIDER).json()
    body = {"task": "look around", "provider_id": provider["id"], "workspace": str(tmp_path)}

    reply = server.call("max", "POST", "/api/v1/runs", json=body)

    assert reply.status_code == 403
    assert reply.json()["error"]["code"] == "workspace_required"


def test_projects_cannot_share_a_folder(server: Server) -> None:
    body = {"name": "w", "path": str(server.folder), "create_folder": True}
    first = server.call("ada", "POST", "/api/v1/workspaces", server.project, json=body)
    inside = {"name": "in", "path": str(server.folder / "sub"), "create_folder": True}

    second = server.call("ada", "POST", "/api/v1/workspaces", "default", json=inside)

    assert first.status_code == 201
    assert second.status_code == 409


def test_permissions_are_kept_per_project(server: Server) -> None:
    auto = {"files": "auto", "commands": "off", "github": "ask"}
    assert server.call("olga", "PUT", "/api/v1/settings/permissions", json=auto).status_code == 200

    mine = server.call("max", "GET", "/api/v1/settings/permissions").json()
    default = server.call("ada", "GET", "/api/v1/settings/permissions", "default").json()

    assert mine == auto
    assert default["files"] == "ask"


def test_the_audit_log_names_who_did_what(server: Server) -> None:
    server.call("max", "POST", "/api/v1/agents", json={})

    entries = server.call("olga", "GET", "/api/v1/audit").json()

    assert any(
        e["actor"] == "max" and e["path"] == "/api/v1/agents" and e["status"] == 403
        for e in entries
    )
    assert PASSWORD not in str(server.call("ada", "GET", "/api/v1/audit").json())


@pytest.mark.parametrize(
    ("method", "path", "role"),
    [
        ("GET", "/api/v1/runs", "viewer"),
        ("POST", "/api/v1/runs", "member"),
        ("POST", "/api/v1/workspaces/1/projectmem", "owner"),
        ("POST", "/api/v1/workspaces/clone", "admin"),
        ("POST", "/api/v1/runsx", "admin"),
        ("DELETE", "/api/v1/something-new", "admin"),
        ("GET", "/api/v1/projects", None),
    ],
)
def test_an_unknown_change_needs_an_administrator(method: str, path: str, role: str | None) -> None:
    assert required_role(method, path) == role


def test_roles_are_ordered() -> None:
    member = ProjectScope("p", "member")

    assert member.at_least("viewer") and member.at_least("member")
    assert not member.at_least("owner") and not member.at_least("admin")
    assert not ProjectScope("", None).at_least("viewer")
    assert ProjectScope("p", None, is_admin=True).at_least("admin")


def test_a_key_is_private_until_its_owner_shares_it(server: Server) -> None:
    created = server.call("max", "POST", "/api/v1/providers", json=PROVIDER)
    url = f"/api/v1/providers/{created.json()['id']}"

    def seen(who: str) -> list[str]:
        return [p["name"] for p in server.call(who, "GET", "/api/v1/providers").json()]

    assert seen("max") == ["local"] and seen("olga") == [] and seen("ada") == []
    body = {"project_ids": [server.project]}
    assert server.call("olga", "PUT", f"{url}/sharing", json=body).status_code == 404
    assert server.call("max", "PUT", f"{url}/sharing", json=body).status_code == 200
    assert seen("olga") == ["local"]
    # Sharing lets others use the key, not change where it is sent.
    assert server.call("olga", "PUT", url, json=PROVIDER).status_code == 403
    assert server.call("olga", "DELETE", url).status_code == 403
