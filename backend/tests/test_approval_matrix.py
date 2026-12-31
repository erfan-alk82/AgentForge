"""Approval contracts shared by initial, delegated and resumed tool calls."""

from dataclasses import replace
from pathlib import Path

import pytest

from agentforge.agent.permissions import allowed, approval, strictest
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.models import Permissions


@pytest.mark.parametrize(
    ("files", "commands", "expected"),
    [
        ("auto", "auto", ("auto", "auto")),
        ("auto", "ask", ("auto", "ask")),
        ("ask", "auto", ("ask", "auto")),
        ("off", "auto", ("off", "auto")),
        ("auto", "off", ("auto", "off")),
    ],
)
def test_snapshot_round_trip(
    tmp_path: Path, files: str, commands: str, expected: tuple[str, str]
) -> None:
    policy = Permissions.model_validate({"files": files, "commands": commands})
    write = TOOLS_BY_NAME["write_file"]
    run = TOOLS_BY_NAME["run_command"]
    for snapshot in (policy, Permissions.model_validate_json(policy.model_dump_json())):
        tools = allowed([write, run], snapshot)
        assert (
            approval(write, {}, snapshot, tmp_path) if write in tools else "off",
            approval(run, {"command": "git status"}, snapshot, tmp_path) if run in tools else "off",
        ) == expected


def test_project_limits_and_independent_mcp_modes() -> None:
    requested = Permissions(files="auto", commands="auto", github="auto")
    limits = Permissions(files="off", commands="ask", github="auto")
    assert strictest(requested, limits) == limits
    tool = replace(TOOLS_BY_NAME["write_file"], integration="mcp")
    assert approval(tool, {}, requested) == "ask"
    automatic = replace(tool, auto_approve=True)
    assert approval(automatic, {}, Permissions()) == "auto"
    assert approval(replace(automatic, always_ask=True), {}, requested) == "ask"
