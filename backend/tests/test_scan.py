"""Workspace scanning (stats, find files) for every engine, plus Python/Rust parity."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from agentforge.agent.scan import PythonScanner, Scanner, extension, load_scanner
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent.workspace import Workspace


def _scanners() -> list[Scanner]:
    scanners: list[Scanner] = [PythonScanner()]
    try:
        scanners.append(load_scanner("rust"))
    except ImportError:
        pass
    return scanners


SCANNERS = _scanners()
HAS_RUST = len(SCANNERS) > 1


@pytest.fixture(params=SCANNERS, ids=lambda s: s.name)
def scanner(request: pytest.FixtureRequest) -> Scanner:
    return request.param  # type: ignore[no-any-return]


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "src" / "deep").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "README.md").write_text("hello")
    (tmp_path / ".env").write_text("A=1")
    (tmp_path / "src" / "main.py").write_bytes(b"print(1)\n")
    (tmp_path / "src" / "deep" / "util.PY").write_bytes(b"x = 1\n")
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text("skip")
    return tmp_path


def test_stats_count_files_dirs_and_bytes(scanner: Scanner, tree: Path) -> None:
    stats = scanner.stats(tree)

    assert (stats.files, stats.dirs, stats.bytes) == (4, 2, 23)
    assert stats.extensions[0].extension == "py" and stats.extensions[0].files == 2
    assert not stats.truncated and stats.engine == scanner.name


def test_stats_stop_at_the_entry_budget(scanner: Scanner, tree: Path) -> None:
    assert scanner.stats(tree, max_entries=2).truncated


def test_find_by_wildcard_or_path_fragment(scanner: Scanner, tree: Path) -> None:
    assert scanner.find(tree, "*.py", max_results=10).paths == ("src/deep/util.PY", "src/main.py")
    assert scanner.find(tree, "DEEP/", max_results=10).paths == ("src/deep/util.PY",)
    limited = scanner.find(tree, "", max_results=1)
    assert len(limited.paths) == 1 and limited.truncated


def test_extension_rules() -> None:
    assert [extension(n) for n in (".env", "a.tar.GZ", "Makefile", "file.")] == ["", "gz", "", ""]


@pytest.mark.anyio
async def test_find_files_tool(tree: Path) -> None:
    workspace = Workspace(tree, max_output_chars=5000, command_timeout_s=10)
    tool = TOOLS_BY_NAME["find_files"]

    found = await tool.handler(workspace, {"pattern": "*.md"})
    none = await tool.handler(workspace, {"pattern": "*.rs"})

    assert found == "README.md" and none == "No files match."
    assert not tool.requires_approval


@pytest.mark.skipif(not HAS_RUST, reason="Rust extension not installed")
def test_rust_matches_python_exactly(tmp_path: Path) -> None:
    rng = random.Random(7)
    names = ["a.py", "B.Py", "notes.md", ".env", "Makefile", "x.tar.gz", "data.json", "img.PNG"]
    for index in range(400):
        depth = rng.randint(0, 4)
        folder = tmp_path.joinpath(*(f"d{rng.randint(0, 3)}" for _ in range(depth)))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{index}-{rng.choice(names)}").write_bytes(b"x" * rng.randint(0, 3000))
    python, rust = SCANNERS

    a, b = python.stats(tmp_path), rust.stats(tmp_path)
    assert (a.files, a.dirs, a.bytes, a.extensions) == (b.files, b.dirs, b.bytes, b.extensions)
    for pattern in ("*.py", "d1/d2", "?-a.py", "json", "*"):
        expected = python.find(tmp_path, pattern, max_results=60)
        actual = rust.find(tmp_path, pattern, max_results=60)
        assert (actual.paths, actual.truncated) == (expected.paths, expected.truncated), pattern
