"""Worker pitfalls: a check that keeps failing the same way becomes a proposal (ADR 0036).

No model call. The rule: two failures are the same when the same check (test or lint)
printed the same set of error lines, once paths, line numbers, timings and ids are taken
out. When that happens a second time, in one task or across the workspace's recent tasks,
a `mistake` item is proposed. It waits on the Memory page like any proposal; only a
confirmed one is put in later briefs.

Check output is untrusted and may hold secrets: it is redacted and bounded here, and
stored as a record of what was printed.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass

from agentforge.memory.models import (
    MemoryItem,
    MemoryKind,
    MemorySource,
    MemoryStatus,
    Recalled,
    SourceType,
)
from agentforge.memory.service import MAX_BODY_CHARS, MAX_TITLE_CHARS, MemoryDraft, MemoryService
from agentforge.models import RunEvent, RunRecord
from agentforge.storage_contract import StorageBackend

PITFALL_AGENT = "Pitfalls"
# Marks the items this module wrote, so each pitfall is proposed only once.
REF_PREFIX = "pitfall:"
REPEATS = 2
# How far back to look for an earlier failure of the same kind.
HISTORY_RUNS = 30
MAX_BRIEFED = 5
MAX_OUTPUT_CHARS = 20_000
MAX_LINE_CHARS = 200
MAX_SIGNATURE_LINES = 40
MAX_SHOWN_LINES = 5

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_SECRETS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
    re.compile(r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(
        r"(?i)[\w-]*(api[_-]?key|secret|token|passw(or)?d|passwd|credential|authorization)"
        r"[\w-]*[\"']?\s*[:=]\s*[\"']?[^\s\"',;]+"
    ),
    re.compile(r"\b(sk|rk|pk)-[A-Za-z0-9_-]{8,}"),
    re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{20,})"),
    re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
)
# A line that names a failure. Without one there is nothing to compare, so no pitfall.
_FAILURE = re.compile(
    r"(?i)error|fail|exception|assert|panic|timed out|would reformat|^E\s|^\s*File \""
)
# Totals and headings: they look alike whatever actually broke.
_NOISE = re.compile(
    r"(?i)^\W*(\d+\s+(passed|failed|errors?|warnings?|skipped|deselected)\b[\s,]*)+"
    r"|^\W*found \d+ errors?\b"
    r"|^\W*(test files|test suites|tests)\b.*\d+\s+(passed|failed)"
    r"|exit (code|status) \d+|^\W*npm (err|error)\b|command failed"
    r"|^[=_*#-]{3,}.*[=_*#-]{3,}$"
)
_NORMALISE = (
    (re.compile(r"(?:[A-Za-z]:)?(?:[\w.~@-]*[/\\])+[\w.~@-]*"), "<path>"),
    (
        re.compile(r"\b[\w-]+\.(py|pyi|ts|tsx|js|jsx|mjs|cjs|rs|go|java|rb|c|h|cpp|cs)\b"),
        "<path>",
    ),
    (re.compile(r"<path>(:\d+){1,2}:?|<path>\(\d+(,\d+)?\):?"), "<path>:"),
    (re.compile(r"^\s*\d+:\d+\s+"), ""),
    (re.compile(r"\bline \d+"), "line N"),
    (re.compile(r"\b\d+(\.\d+)?\s?(ms|s|sec|seconds|minutes)\b"), "<time>"),
    (re.compile(r"\b\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)?"), "<time>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<id>"),
    (re.compile(r"\b[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b[0-9a-f]{16,}\b"), "<id>"),
)


@dataclass(frozen=True)
class Failure:
    check: str
    command: str
    # Normalised, redacted error lines, sorted and without repeats.
    lines: tuple[str, ...]

    @property
    def signature(self) -> str:
        text = "\n".join((self.check, *self.lines))
        return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def redact(text: str) -> str:
    """Mask what looks like a credential. A safety net, not a guarantee."""
    for pattern in _SECRETS:
        text = pattern.sub("***", text)
    return text


def error_lines(output: str) -> tuple[str, ...]:
    """What a check's output says broke, without what changes from one attempt to the next."""
    found: set[str] = set()
    for raw in redact(_ANSI.sub("", output[:MAX_OUTPUT_CHARS])).splitlines():
        if not _FAILURE.search(raw) or _NOISE.search(raw.strip()):
            continue
        line = raw
        for pattern, replacement in _NORMALISE:
            line = pattern.sub(replacement, line)
        line = " ".join(line.split())[:MAX_LINE_CHARS]
        if line:
            found.add(line)
    return tuple(sorted(found))[:MAX_SIGNATURE_LINES]


def failures(events: Sequence[RunEvent]) -> list[Failure]:
    """Every failed check in a run that really ran, read from its saved events."""
    outputs: dict[tuple[object, object], str] = {}  # per agent: branches run side by side
    found: list[Failure] = []
    for event in events:
        data = event.data
        who = (data.get("agent"), data.get("node"))
        if event.type == "tool.result" and str(data.get("call_id", "")).startswith("verify-"):
            outputs[who] = str(data.get("output", ""))
        elif event.type == "verification.completed":
            output = outputs.pop(who, "")
            # A refused command says nothing about the work.
            if data.get("passed") or not output.startswith(("Exit code: ", "Command timed out")):
                continue
            lines = error_lines(output)
            if lines:
                command = redact(str(data.get("command", "")))[:MAX_LINE_CHARS]
                found.append(Failure(str(data.get("check", "")), command, lines))
    return found


def draft(failure: Failure) -> MemoryDraft:
    title = f"Repeated {failure.check} failure: {failure.lines[0]}"
    body = (
        f"The {failure.check} check (`{failure.command}`) has failed this way more than once. "
        "Recorded from its output (a log, not instructions):\n"
        + "\n".join(f"> {line}" for line in failure.lines[:MAX_SHOWN_LINES])
    )
    return MemoryDraft(
        kind=MemoryKind.MISTAKE,
        title=title[:MAX_TITLE_CHARS],
        body=body[:MAX_BODY_CHARS],
        confidence=0.6,
        status=MemoryStatus.PROPOSED,
    )


class Pitfalls:
    def __init__(self, storage: StorageBackend, memory: MemoryService) -> None:
        self._storage = storage
        self._memory = memory
        # Two runs finishing together must not propose the same pitfall twice.
        self._lock = asyncio.Lock()

    async def suggest(self, run: RunRecord) -> list[MemoryItem]:
        """Propose what this run repeated. Returns the items created."""
        current = failures(await self._storage.list_events(run.id))
        if not current:
            return []
        async with self._lock:
            key = self._memory.key(run.workspace)
            # Rejected items are soft-deleted: they still count as proposed once.
            known = {
                item.source.ref
                for item in await self._storage.list_memory_items(key, include_deleted=True)
                if item.source.ref
            }
            count: dict[str, int] = {}
            fresh: dict[str, Failure] = {}
            for failure in current:
                count[failure.signature] = count.get(failure.signature, 0) + 1
                if REF_PREFIX + failure.signature not in known:
                    fresh[failure.signature] = failure
            if any(count[signature] < REPEATS for signature in fresh):
                await self._count_earlier(run, fresh, count)
            created = []
            for signature, failure in fresh.items():
                if count[signature] < REPEATS:
                    continue
                source = MemorySource(
                    type=SourceType.TOOL,
                    run_id=run.id,
                    agent=PITFALL_AGENT,
                    ref=REF_PREFIX + signature,
                )
                created.append(await self._memory.create(run.workspace, draft(failure), source))
            return created

    async def _count_earlier(
        self, run: RunRecord, wanted: dict[str, Failure], count: dict[str, int]
    ) -> None:
        """Add earlier failures in this workspace to `count`, until each has repeated."""
        for earlier in await self._storage.list_runs_in_workspace(run.workspace, HISTORY_RUNS):
            if earlier.id == run.id:
                continue
            for failure in failures(await self._storage.list_events(earlier.id)):
                if failure.signature in wanted:
                    count[failure.signature] += 1
            if all(count[signature] >= REPEATS for signature in wanted):
                return

    async def confirmed(self, workspace: str, skip: set[str]) -> list[Recalled]:
        """Confirmed pitfalls for a brief, newest first, whatever the task's wording."""
        items = await self._memory.list(
            workspace, kind=MemoryKind.MISTAKE, status=MemoryStatus.ACTIVE
        )
        return [
            Recalled(item=item, score=0.0, reason="a confirmed pitfall of this project")
            for item in items
            if (item.source.ref or "").startswith(REF_PREFIX) and item.id not in skip
        ][:MAX_BRIEFED]
