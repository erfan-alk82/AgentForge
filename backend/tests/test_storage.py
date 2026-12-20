"""Storage migrations keep databases created by older versions working."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from agentforge.models import RunStatus
from agentforge.providers.base import Usage, usage_from
from agentforge.storage import Storage

V0_1_RUNS_TABLE = """
CREATE TABLE runs (
    id TEXT PRIMARY KEY, task TEXT NOT NULL, provider_id TEXT NOT NULL,
    workspace TEXT NOT NULL, status TEXT NOT NULL, result TEXT, error TEXT,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
INSERT INTO runs VALUES ('r1', 'old task', 'p1', '/ws', 'completed', 'ok', NULL,
    '2026-12-05T10:00:00+00:00', '2026-12-05T10:00:00+00:00');
"""


@pytest.mark.sqlite_only
@pytest.mark.anyio
async def test_v0_1_database_gains_token_columns(tmp_path: Path) -> None:
    db = tmp_path / "old.db"
    with sqlite3.connect(db) as conn:
        conn.executescript(V0_1_RUNS_TABLE)

    storage = Storage(db)
    run = await storage.get_run("r1")
    await storage.update_run_usage("r1", 10, 5)
    updated = await storage.get_run("r1")
    storage.close()

    assert run is not None and run.status is RunStatus.COMPLETED
    assert (run.input_tokens, run.output_tokens) == (0, 0)
    assert updated is not None and (updated.input_tokens, updated.output_tokens) == (10, 5)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"usage": {"prompt_tokens": 7, "completion_tokens": 3}}, Usage(7, 3)),
        ({"usage": {"prompt_tokens": "7", "completion_tokens": -1}}, Usage(0, 0)),
        ({}, Usage(0, 0)),
    ],
)
def test_usage_parsing_tolerates_missing_or_bad_values(
    body: dict[str, object], expected: Usage
) -> None:
    assert usage_from(body, "prompt_tokens", "completion_tokens") == expected
