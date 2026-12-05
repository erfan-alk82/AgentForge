"""Security and behaviour tests for workspace-scoped operations."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentforge.agent.workspace import Workspace, WorkspaceError, validate_workspace_root


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path, max_output_chars=100, command_timeout_s=30)


@pytest.mark.parametrize("path", ["../outside.txt", "a/../../outside.txt"])
def test_rejects_relative_traversal(ws: Workspace, path: str) -> None:
    with pytest.raises(WorkspaceError, match="outside the workspace"):
        ws.resolve(path)


def test_rejects_absolute_path_outside_workspace(ws: Workspace, tmp_path: Path) -> None:
    with pytest.raises(WorkspaceError, match="outside the workspace"):
        ws.resolve(str(tmp_path.parent / "elsewhere.txt"))


@pytest.mark.anyio
async def test_write_then_read_round_trip(ws: Workspace) -> None:
    message = await ws.write_file("notes/todo.txt", "hello")

    assert message.startswith("Created notes/todo.txt")
    assert await ws.read_file("notes/todo.txt") == "hello"
    assert "notes/" in await ws.list_directory(".")


@pytest.mark.anyio
async def test_write_preserves_line_endings(ws: Workspace, tmp_path: Path) -> None:
    await ws.write_file("unix.txt", "a\nb\n")

    assert (tmp_path / "unix.txt").read_bytes() == b"a\nb\n"


@pytest.mark.anyio
async def test_read_truncates_long_files(ws: Workspace) -> None:
    await ws.write_file("big.txt", "x" * 500)

    content = await ws.read_file("big.txt")

    assert content.startswith("x" * 100)
    assert "400 characters truncated" in content


@pytest.mark.anyio
async def test_refuses_binary_files(ws: Workspace, tmp_path: Path) -> None:
    (tmp_path / "image.bin").write_bytes(b"\x89PNG\x00\x00")

    with pytest.raises(WorkspaceError, match="binary"):
        await ws.read_file("image.bin")


@pytest.mark.anyio
async def test_run_command_runs_in_workspace(ws: Workspace, tmp_path: Path) -> None:
    (tmp_path / "marker.txt").write_text("m")

    result = await ws.run_command("echo agentforge")

    assert result.exit_code == 0
    assert "agentforge" in result.output
    assert not result.timed_out


def test_workspace_root_must_be_absolute_and_not_filesystem_root(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceError, match="absolute"):
        validate_workspace_root("relative/dir", create=False)
    with pytest.raises(WorkspaceError, match="root"):
        validate_workspace_root(tmp_path.anchor, create=False)
    with pytest.raises(WorkspaceError, match="does not exist"):
        validate_workspace_root(str(tmp_path / "missing"), create=False)
