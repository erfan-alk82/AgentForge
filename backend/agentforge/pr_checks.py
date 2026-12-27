"""Read the checks of one commit on GitHub (ADR 0043).

This only reads and classifies; what to do about a result is the caller's decision. Names,
summaries and logs come from whoever wrote the workflow and what it ran: untrusted text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from agentforge.github_service import GitHubClient, GitHubError

# "not_run": cancelled, never started or waiting on a person. Says nothing about the code.
Outcome = Literal["passed", "failed", "pending", "not_run", "none"]

PAGE = 100
MAX_LOG_BYTES = 64_000
LOG_LINES = 40
_PASSED = frozenset({"success", "neutral", "skipped"})
_FAILED = frozenset({"failure", "timed_out"})
_STAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ", re.MULTILINE)


@dataclass(frozen=True)
class Check:
    name: str
    outcome: Outcome
    url: str = ""
    # The check run's id; 0 for a commit status, which has no output to read.
    run_id: int = 0
    # A GitHub Actions job, whose log can be read.
    actions: bool = False
    summary: str = ""


@dataclass(frozen=True)
class Report:
    outcome: Outcome
    checks: tuple[Check, ...]


def overall(checks: tuple[Check, ...]) -> Outcome:
    """Pending until everything finished; then failures before anything that didn't run."""
    found = {check.outcome for check in checks}
    for outcome in ("pending", "failed", "not_run", "passed"):
        if outcome in found:
            return outcome
    return "none"


async def read_checks(client: GitHubClient, repo: str, sha: str) -> Report:
    """Every check run and commit status of `sha`."""
    params = {"per_page": PAGE}
    path = f"/repos/{repo}/commits/{sha}"
    runs = await client.request("GET", f"{path}/check-runs", params=params)
    status = await client.request("GET", f"{path}/status", params=params)
    checks = [await _check_run(client, repo, item) for item in runs.get("check_runs", [])]
    checks += [_status(item) for item in status.get("statuses", [])]
    # What wasn't read can't be called passed.
    if int(runs.get("total_count", 0)) > PAGE or int(status.get("total_count", 0)) > PAGE:
        checks.append(Check("More checks than AgentForge reads", "not_run"))
    return Report(overall(tuple(checks)), tuple(checks))


async def _check_run(client: GitHubClient, repo: str, item: dict[str, Any]) -> Check:
    run_id = int(item.get("id", 0))
    actions = (item.get("app") or {}).get("slug") == "github-actions"
    output = item.get("output") or {}
    summary = "\n".join(str(output[k]) for k in ("title", "summary", "text") if output.get(k))
    outcome: Outcome = "not_run"
    if item.get("status") != "completed":
        outcome = "pending"
    elif item.get("conclusion") in _PASSED:
        outcome = "passed"
    elif item.get("conclusion") in _FAILED:
        outcome = "failed"
        if actions and not await _ran(client, repo, run_id):
            outcome = "not_run"
    return Check(
        name=str(item.get("name", "check")),
        outcome=outcome,
        url=str(item.get("html_url") or ""),
        run_id=run_id,
        actions=actions,
        summary=summary,
    )


def _status(item: dict[str, Any]) -> Check:
    states: dict[str, Outcome] = {"success": "passed", "pending": "pending"}
    return Check(
        name=str(item.get("context", "status")),
        outcome=states.get(str(item.get("state")), "failed"),
        url=str(item.get("target_url") or ""),
        summary=str(item.get("description") or ""),
    )


async def _ran(client: GitHubClient, repo: str, job_id: int) -> bool:
    """Whether a failed job executed any step: one that got no runner has none."""
    try:
        job = await client.request("GET", f"/repos/{repo}/actions/jobs/{job_id}")
    except GitHubError as exc:
        if exc.retry_after is not None:
            raise
        return True  # can't tell, so it counts as the failure GitHub says it is
    return any(step.get("conclusion") not in (None, "skipped") for step in job.get("steps", []))


async def failure_output(client: GitHubClient, repo: str, check: Check) -> str:
    """What a failed check said: its summary, its annotations and the end of its log."""
    parts = [check.summary]
    if check.run_id:
        base = f"/repos/{repo}/check-runs/{check.run_id}"
        try:
            notes = await client.request("GET", f"{base}/annotations", params={"per_page": 20})
            parts += [f"{n.get('path')}:{n.get('start_line')}: {n.get('message')}" for n in notes]
        except GitHubError as exc:
            if exc.retry_after is not None:
                raise
    if check.actions:
        try:
            path = f"/repos/{repo}/actions/jobs/{check.run_id}/logs"
            parts.append(_relevant(await client.tail(path, MAX_LOG_BYTES)))
        except GitHubError as exc:
            if exc.retry_after is not None:
                raise
    return "\n".join(part for part in parts if part)


def _relevant(log: str) -> str:
    """The lines up to the last reported error: what follows is usually clean-up."""
    lines = _STAMP.sub("", log.replace("\r\n", "\n")).split("\n")
    errors = [n for n, line in enumerate(lines) if "##[error]" in line]
    end = errors[-1] + 1 if errors else len(lines)
    return "\n".join(lines[max(0, end - LOG_LINES) : end])
