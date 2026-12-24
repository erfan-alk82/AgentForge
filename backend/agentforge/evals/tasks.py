"""The fixed task set. Code decides whether each task was done, never a model.

A task seeds a workspace and then either reads files (`check`) or runs a Python
script against the code the agent wrote (`script`). A script stays outside the
workspace, so the agent can't change what it is judged by.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Task:
    id: str
    # The same kinds of task that routing uses (routing.py).
    kind: str
    prompt: str
    files: Mapping[str, str] = field(default_factory=dict)
    check: Callable[[Path], bool] | None = None
    # Python that must finish without an error, with the workspace importable.
    script: str | None = None

    @property
    def runs_model_code(self) -> bool:
        return self.script is not None


def _reads(path: str, expected: str) -> Callable[[Path], bool]:
    def check(root: Path) -> bool:
        file = root / path
        return file.is_file() and file.read_text(encoding="utf-8").strip() == expected

    return check


def _config_is_updated(root: Path) -> bool:
    try:
        config = json.loads((root / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return config == {"name": "demo", "retries": 3, "debug": False}


LOG = """INFO start
ERROR disk full
INFO retry
ERROR timeout
WARN slow
ERROR refused
INFO stop
"""

TASKS: tuple[Task, ...] = (
    Task(
        id="create-file",
        kind="single_file",
        prompt="Create the file notes/hello.txt containing exactly: Hello, AgentForge",
        check=_reads("notes/hello.txt", "Hello, AgentForge"),
    ),
    Task(
        id="edit-config",
        kind="single_file",
        prompt="In config.json set retries to 3 and debug to false. Change nothing else.",
        files={"config.json": '{"name": "demo", "retries": 1, "debug": true}\n'},
        check=_config_is_updated,
    ),
    Task(
        id="count-errors",
        kind="single_file",
        prompt=(
            "Count the lines in logs/app.log that start with ERROR and write only that "
            "number to answer.txt."
        ),
        files={"logs/app.log": LOG},
        check=_reads("answer.txt", "3"),
    ),
    Task(
        id="fix-paging",
        kind="single_file",
        prompt=(
            "page(items, number, size) in pager.py returns the wrong items. Page numbers "
            "start at 1. Fix it."
        ),
        files={
            "pager.py": (
                "def page(items, number, size):\n"
                "    start = number * size\n"
                "    return items[start : start + size]\n"
            )
        },
        script=(
            "from pager import page\n"
            "assert page([1, 2, 3, 4, 5], 1, 2) == [1, 2]\n"
            "assert page([1, 2, 3, 4, 5], 3, 2) == [5]\n"
            "assert page([], 1, 2) == []\n"
        ),
    ),
    Task(
        id="slugify",
        kind="single_file",
        prompt=(
            "Create slug.py with slugify(text): lower case, every run of characters other "
            "than a-z and 0-9 becomes one hyphen, with no hyphen at either end."
        ),
        script=(
            "from slug import slugify\n"
            "assert slugify('Hello, World!') == 'hello-world'\n"
            "assert slugify('  A  b__C 9 ') == 'a-b-c-9'\n"
            "assert slugify('---') == ''\n"
        ),
    ),
    Task(
        id="rename-function",
        kind="one_module",
        prompt="Rename the function calc in shop/prices.py to total_price and update its users.",
        files={
            "shop/__init__.py": "",
            "shop/prices.py": "def calc(prices):\n    return sum(prices)\n",
            "shop/cart.py": (
                "from shop.prices import calc\n\n\n"
                "def checkout(cart):\n"
                "    return calc(cart)\n"
            ),
        },
        script=(
            "from shop import prices\n"
            "from shop.cart import checkout\n"
            "assert checkout([2, 3]) == 5\n"
            "assert prices.total_price([1]) == 1\n"
            "assert not hasattr(prices, 'calc')\n"
        ),
    ),
)
