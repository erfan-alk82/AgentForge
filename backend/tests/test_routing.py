"""A task's difficulty decides its model tier, and says why (ADR 0025)."""

from __future__ import annotations

from agentforge.budgets import used_up
from agentforge.models import ProviderKind, ProviderLimits, ProviderRecord, ProviderUsage, utcnow
from agentforge.routing import route
from agentforge.tiers import from_tier_down

REPOSITORY = ["app/users.py", "tests/test_users.py", "web/Users.tsx"]


def test_a_single_file_and_a_cross_module_change_get_different_tiers() -> None:
    single = route(["app/users.py"], REPOSITORY)
    crossing = route(["app/users.py", "web/Users.tsx"], REPOSITORY)

    assert single == ("economy", "a single file, app/users.py, with tests")
    assert crossing == ("strong", "cross-module change: app, web")


def test_missing_tests_size_and_unknown_files_are_told_apart() -> None:
    assert route(["app/new.py"], REPOSITORY)[0] == "mid"
    assert route(["app/new.py", "tests/test_new.py"], REPOSITORY)[0] == "economy"
    assert route(["app/a.py", "app/b.py"], REPOSITORY)[0] == "mid"
    assert route([f"app/{n}.py" for n in "abcd"], REPOSITORY)[0] == "strong"
    assert route(["tests/test_users.py"], REPOSITORY)[0] == "economy"
    assert route([], REPOSITORY)[0] == "default"


def test_a_used_up_budget_and_the_cheaper_tiers() -> None:
    record = ProviderRecord(
        id="p",
        name="P",
        kind=ProviderKind.OPENAI_COMPATIBLE,
        model="m",
        base_url="http://localhost:1/v1",
        limits=ProviderLimits(tokens_per_day=10),
        created_at=utcnow(),
    )
    assert used_up(record, ProviderUsage()) is None
    assert used_up(record, ProviderUsage(input_tokens=10)) == "daily token budget"
    assert from_tier_down("mid") == ["mid", "economy", "local"]
    assert from_tier_down("local") == ["local"]
