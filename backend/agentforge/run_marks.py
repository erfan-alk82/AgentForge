"""What a task must keep doing, however it is continued (ADR 0053).

A task that was given an earlier one's text inherits its marks, so they hold over any number of
follow-ups. Kept apart from the checkpoint, which is dropped when a task completes.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from agentforge.storage_contract import StorageBackend

SETTING_PREFIX = "run_marks"
# The issue a specification was written from (#204); its tasks inherit that privacy.
SPEC_ISSUE_PREFIX = "spec_issue"


@dataclass(frozen=True)
class RunMarks:
    # It was given text from a private repository: writing elsewhere asks, nothing is memorised.
    private: bool = False
    # Started without a person (#207): every changing action asks, whatever is allowed.
    always_ask: bool = False


async def of(storage: StorageBackend, run_id: str) -> RunMarks:
    stored = await storage.get_setting(f"{SETTING_PREFIX}:{run_id}")
    return RunMarks(**stored) if stored else RunMarks()


async def private_spec(storage: StorageBackend, spec_id: str) -> bool:
    stored = await storage.get_setting(f"{SPEC_ISSUE_PREFIX}:{spec_id}")
    return bool(stored and stored.get("private"))


async def inherit(
    storage: StorageBackend,
    earlier: list[str | None],
    *,
    private: bool = False,
    always_ask: bool = False,
) -> RunMarks:
    """The marks of a new task: its own, plus those of every task whose text it is given."""
    for run_id in dict.fromkeys(i for i in earlier if i):
        marks = await of(storage, run_id)
        private, always_ask = private or marks.private, always_ask or marks.always_ask
    return RunMarks(private=private, always_ask=always_ask)


async def keep(storage: StorageBackend, run_id: str, marks: RunMarks) -> None:
    if marks != RunMarks():
        await storage.set_setting(f"{SETTING_PREFIX}:{run_id}", asdict(marks))
