"""Search behaviour, run against every available engine, plus Python/Rust parity."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from agentforge.agent.search import (
    PythonSearchEngine,
    SearchEngine,
    SearchQuery,
    load_engine,
)
from agentforge.agent.tools import TOOLS_BY_NAME
from agentforge.agent.workspace import Workspace, WorkspaceError


def _engines() -> list[SearchEngine]:
    engines: list[SearchEngine] = [PythonSearchEngine()]
    try:
        engines.append(load_engine("rust"))
    except ImportError:
        pass
    return engines


ENGINES = _engines()
HAS_RUST = len(ENGINES) > 1


@pytest.fixture(params=ENGINES, ids=lambda e: e.name)
def engine(request: pytest.FixtureRequest) -> SearchEngine:
    return request.param  # type: ignore[no-any-return]


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("import os\ndef main():\n    return TODO\n")
    (tmp_path / "src" / "util.js").write_text("// todo: refactor\nexport const x = 1;\n")
    (tmp_path / "crlf.txt").write_bytes(b"first line\r\nTODO second\r\n")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "dep.js").write_text("TODO in dependency\n")
    (tmp_path / "image.bin").write_bytes(b"TODO\x00\x01\x02")
    return tmp_path


def _found(engine: SearchEngine, root: Path, **kwargs: object) -> list[tuple[str, int, str]]:
    result = engine.search(root, SearchQuery(**kwargs))  # type: ignore[arg-type]
    return [(m.path, m.line, m.text) for m in result.matches]


def test_literal_search_in_name_order_skipping_vendor_and_binary(
    engine: SearchEngine, tree: Path
) -> None:
    assert _found(engine, tree, pattern="TODO") == [
        ("crlf.txt", 2, "TODO second"),
        ("src/app.py", 3, "    return TODO"),
    ]


def test_case_insensitive_and_glob(engine: SearchEngine, tree: Path) -> None:
    assert _found(engine, tree, pattern="todo", case_sensitive=False, glob="*.js") == [
        ("src/util.js", 1, "// todo: refactor"),
    ]


def test_regex_anchors_apply_per_line(engine: SearchEngine, tree: Path) -> None:
    assert _found(engine, tree, pattern=r"^def \w+", is_regex=True) == [
        ("src/app.py", 2, "def main():"),
    ]


def test_literal_mode_escapes_regex_characters(engine: SearchEngine, tree: Path) -> None:
    assert _found(engine, tree, pattern="main()") == [("src/app.py", 2, "def main():")]


def test_truncates_after_max_matches(engine: SearchEngine, tmp_path: Path) -> None:
    (tmp_path / "many.txt").write_text("hit\n" * 10)

    result = engine.search(tmp_path, SearchQuery(pattern="hit", max_matches=3))

    assert [m.line for m in result.matches] == [1, 2, 3]
    assert result.truncated is True


def test_exact_max_matches_is_not_truncated(engine: SearchEngine, tmp_path: Path) -> None:
    (tmp_path / "three.txt").write_text("hit\n" * 3)

    result = engine.search(tmp_path, SearchQuery(pattern="hit", max_matches=3))

    assert len(result.matches) == 3 and result.truncated is False


@pytest.mark.parametrize("bad", ["", "("])
def test_rejects_empty_or_invalid_patterns(engine: SearchEngine, tree: Path, bad: str) -> None:
    with pytest.raises(WorkspaceError):
        engine.search(tree, SearchQuery(pattern=bad, is_regex=True))


@pytest.mark.anyio
async def test_search_tool_formats_matches(tree: Path) -> None:
    ws = Workspace(tree, max_output_chars=10_000, command_timeout_s=5)

    output = await TOOLS_BY_NAME["search_files"].handler(ws, {"pattern": "todo"})

    assert "src/app.py:3:     return TODO" in output
    assert output.endswith("3 matches in 3 files.")


def _random_tree(root: Path, seed: int) -> None:
    rng = random.Random(seed)
    words = ["alpha", "beta", "TODO", "fixme", "Ünïcode", "x = 1", "def run():", "\t", "naïve"]
    for index in range(40):
        folder = root / rng.choice(["a", "b", "a/deep", "c"])
        folder.mkdir(parents=True, exist_ok=True)
        lines = [" ".join(rng.choices(words, k=rng.randint(0, 6))) for _ in range(30)]
        newline = rng.choice(["\n", "\r\n"])
        name = f"f{index}{rng.choice(['.py', '.txt', '.md'])}"
        (folder / name).write_bytes(newline.join(lines).encode("utf-8"))


@pytest.mark.skipif(not HAS_RUST, reason="Rust extension agentforge_core not installed")
@pytest.mark.parametrize(
    "query",
    [
        SearchQuery(pattern="TODO"),
        SearchQuery(pattern="todo", case_sensitive=False),
        SearchQuery(pattern="ünïcode", case_sensitive=False),
        SearchQuery(pattern=r"^def \w+\(\):$", is_regex=True),
        SearchQuery(pattern=r"(alpha|beta)\s+x", is_regex=True, glob="*.py"),
        SearchQuery(pattern="a", max_matches=17),
    ],
    ids=["literal", "ignorecase", "unicode", "anchored-regex", "regex-glob", "truncate"],
)
def test_rust_matches_python_exactly(tmp_path: Path, query: SearchQuery) -> None:
    _random_tree(tmp_path, seed=7)
    python, rust = ENGINES

    expected = python.search(tmp_path, query)
    actual = rust.search(tmp_path, query)

    assert actual.matches == expected.matches
    assert actual.truncated == expected.truncated
