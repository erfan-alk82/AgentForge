"""The evaluation harness, run with a fake model (ADR 0038)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agentforge.evals.__main__ import main
from agentforge.evals.config import ConfigError, load
from agentforge.evals.runner import passes
from agentforge.evals.tasks import TASKS
from agentforge.models import ProviderRecord
from agentforge.providers import (
    AssistantTurn,
    Message,
    ProviderError,
    ToolCall,
    ToolSpec,
    Usage,
)

BY_ID = {task.id: task for task in TASKS}

SOLUTIONS = {
    "create-file": {"notes/hello.txt": "Hello, AgentForge\n"},
    "edit-config": {"config.json": '{"name": "demo", "retries": 3, "debug": false}'},
    "count-errors": {"answer.txt": "3\n"},
    "fix-paging": {
        "pager.py": (
            "def page(items, number, size):\n"
            "    return items[(number - 1) * size : number * size]\n"
        )
    },
    "slugify": {
        "slug.py": (
            "import re\n\n\n"
            "def slugify(text):\n"
            "    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')\n"
        )
    },
    "rename-function": {
        "shop/prices.py": "def total_price(prices):\n    return sum(prices)\n",
        "shop/cart.py": (
            "from shop.prices import total_price\n\n\n"
            "def checkout(cart):\n"
            "    return total_price(cart)\n"
        ),
    },
}

LOCAL = {
    "tier": "local",
    "name": "solver",
    "base_url": "http://localhost:11434/v1",
    "model": "fake-small",
}
REMOTE = {
    "tier": "mid",
    "name": "hosted",
    "base_url": "https://models.example.test/v1",
    "model": "fake-large",
    "input_price": 1.0,
    "output_price": 2.0,
}


class Fake:
    """Writes each task's solution, unless the model is called "idle" or "broken"."""

    def __init__(self, record: ProviderRecord, seen: list[list[str]]) -> None:
        self.record = record
        self.seen = seen

    async def chat(self, messages: list[Message], tools: list[ToolSpec]) -> AssistantTurn:
        self.seen.append([tool.name for tool in tools])
        if self.record.name == "broken":
            raise ProviderError("unreachable", "Could not reach the server.")
        usage = Usage(input_tokens=1000, output_tokens=100)
        if self.record.name == "idle" or any(m.role == "tool" for m in messages):
            return AssistantTurn(text="Done.", usage=usage)
        task = next(t for t in TASKS if t.prompt == messages[1].content)
        calls = tuple(
            ToolCall(id=path, name="write_file", arguments={"path": path, "content": content})
            for path, content in SOLUTIONS[task.id].items()
        )
        return AssistantTurn(text="", tool_calls=calls, usage=usage)


def _models(tmp_path: Path, *models: dict[str, Any]) -> str:
    path = tmp_path / "models.json"
    path.write_text(json.dumps({"models": list(models)}), encoding="utf-8")
    return str(path)


def _run(tmp_path: Path, models: list[dict[str, Any]], *extra: str) -> tuple[int, Any, list]:
    seen: list[list[str]] = []
    output = tmp_path / "results.json"
    code = main(
        ["--models", _models(tmp_path, *models), "--json", str(output), *extra],
        connect=lambda record: Fake(record, seen),
    )
    data = json.loads(output.read_text(encoding="utf-8")) if output.exists() else None
    return code, data, seen


def test_compares_models_on_every_task(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    idle = {**LOCAL, "tier": "economy", "name": "idle"}
    code, data, seen = _run(tmp_path, [LOCAL, idle], "--run-model-code")

    assert code == 0
    solver, lazy = data["summary"]
    assert (solver["passed"], solver["runs"]) == (len(TASKS), len(TASKS))
    assert (lazy["passed"], lazy["runs"]) == (0, len(TASKS))
    assert solver["cost"] == 0.0  # local models are free
    assert solver["tokens"] > 0
    # No commands, GitHub, MCP or memory: only the file tools.
    assert {name for names in seen for name in names} == {
        "list_directory",
        "read_file",
        "search_files",
        "write_file",
        "edit_file",
    }
    text = capsys.readouterr().out
    assert f"Runs: {len(TASKS) * 2} " in text
    assert f"{len(TASKS)}/{len(TASKS)} (100%)" in text


def test_model_code_is_only_run_when_asked(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    code, data, _ = _run(tmp_path, [LOCAL])

    assert code == 0
    ran = {run["task"] for run in data["runs"]}
    assert ran == {task.id for task in TASKS if not task.runs_model_code}
    assert "Skipped without --run-model-code: fix-paging" in capsys.readouterr().out


def test_an_unreachable_model_is_not_a_failed_task(tmp_path: Path) -> None:
    code, data, _ = _run(tmp_path, [{**LOCAL, "name": "broken"}], "--task", "create-file")

    assert code == 0
    row = data["summary"][0]
    assert (row["runs"], row["errors"], row["success_rate"]) == (0, 1, None)


def test_remote_models_need_a_flag(tmp_path: Path) -> None:
    code, data, seen = _run(tmp_path, [REMOTE], "--task", "create-file")
    assert (code, data, seen) == (2, None, [])

    code, data, _ = _run(tmp_path, [REMOTE], "--task", "create-file", "--allow-remote")
    assert code == 0
    # Two calls of 1000 input and 100 output tokens.
    assert data["summary"][0]["cost"] == pytest.approx(0.0024)


def test_unknown_prices_show_as_unknown(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    unpriced = {k: v for k, v in REMOTE.items() if not k.endswith("_price")}
    code, data, _ = _run(tmp_path, [unpriced], "--task", "create-file", "--allow-remote")

    assert code == 0
    assert data["summary"][0]["cost"] is None
    assert "unknown" in capsys.readouterr().out

    code, _, seen = _run(tmp_path, [unpriced], "--allow-remote", "--cost-limit", "1")
    assert (code, seen) == (2, [])


def test_the_cost_limit_stops_the_evaluation(tmp_path: Path) -> None:
    code, data, seen = _run(tmp_path, [REMOTE], "--allow-remote", "--cost-limit", "0.003")

    assert code == 3
    assert data["stopped_at_cost_limit"] is True
    assert [run["task"] for run in data["runs"]] == ["create-file"]
    assert len(seen) == 2


def test_dry_run_calls_no_model(tmp_path: Path) -> None:
    code, data, seen = _run(tmp_path, [REMOTE], "--dry-run")

    assert (code, data, seen) == (0, None, [])


def test_keys_come_from_the_environment(tmp_path: Path) -> None:
    models = Path(_models(tmp_path, {**REMOTE, "api_key_env": "EVAL_KEY"}))

    with pytest.raises(ConfigError, match="EVAL_KEY"):
        load(models, {})
    assert load(models, {"EVAL_KEY": "test-value"})[0].record.api_key == "test-value"

    with pytest.raises(ConfigError, match="not a valid models file") as error:
        load(Path(_models(tmp_path, {**REMOTE, "api_key": "typed-in"})), {})
    assert "typed-in" not in str(error.value)


def test_a_key_is_not_sent_over_plain_http(tmp_path: Path) -> None:
    model = {**REMOTE, "base_url": "http://models.example.test/v1", "api_key_env": "EVAL_KEY"}

    with pytest.raises(ConfigError, match="https"):
        load(Path(_models(tmp_path, model)), {"EVAL_KEY": "test-value"})


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_each_check_accepts_the_solution_and_nothing_less(task: Any, tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    for name, content in task.files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, encoding="utf-8")
    root.mkdir(exist_ok=True)
    assert passes(task, root) is False

    for name, content in SOLUTIONS[task.id].items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, encoding="utf-8")
    assert passes(task, root) is True


def test_a_check_is_not_passed_by_exiting_early(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "slug.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")

    assert passes(BY_ID["slugify"], root) is False
