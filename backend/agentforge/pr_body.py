"""The text of a pull request, written by code from what was recorded (ADR 0037).

The body may be public, and much of what goes into it was written by a model or printed by
a command. Everything from outside this module is redacted, escaped and cut to length, so
it cannot leave its block, mention anyone or close an issue. Nothing here reads a model's
opinion of itself: what was not recorded is said to be missing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

# GitHub refuses a body over 65536 characters.
MAX_BODY_CHARS = 60_000
MAX_OUTPUT_CHARS = 3000
MAX_OUTPUT_LINES = 40
MAX_LINE_CHARS = 500
MAX_CRITERIA = 30
MAX_ISSUES = 10
MAX_NOTES = 8
MAX_TASKS = 50
MAX_TITLE_CHARS = 120

_ZWSP = "\u200b"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

_SECRETS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"\b(?:sk|rk|pk)-[A-Za-z0-9_-]{12,}"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat|glpat|xox[abprs])[-_][A-Za-z0-9_-]{12,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
)
_ASSIGNED = re.compile(
    r"(?i)\b([\w-]*(?:secret|token|password|passwd|api[_-]?key|authorization|credential)[\w-]*"
    r"[\"']?\s*[:=]\s*)((?:bearer |basic )?[\"']?[^\s\"',;]{4,}[\"']?)"
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_URL = re.compile(r"(?i)\b(?:[a-z][a-z0-9+.-]*://|www\.)[^\s\"'<>`)\]]+")
_SCP = re.compile(r"\b[\w.-]+@[\w.-]+:[\w./~-]+")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_ADDRESS = re.compile(r"\b(?:localhost|\d{1,3}(?:\.\d{1,3}){3})(?::\d{1,5})?\b")
# Absolute paths. A folder name may hold spaces when another separator follows it.
_WINDOWS_PATH = re.compile(
    r"(?:\b[A-Za-z]:[\\/]+|\\\\)(?:[^\\/\n\"'<>|:*?]+[\\/]+)*[^\s\\/\"'<>|:*?]*"
)
_POSIX_PATH = re.compile(r"(?<![\w.<>~/-])~?/(?:[^/\s\"'<>:]+(?: [^/\s\"'<>:]+)*/)+[^\s\"'<>:]*")


@dataclass(frozen=True)
class Redactor:
    """Takes out what must not be published: known values first, then what looks like one."""

    # Secrets and private addresses this installation knows about.
    secrets: tuple[str, ...] = ()
    # Folders of this machine; the workspace itself reads as ".".
    workspace: str = ""
    folders: tuple[str, ...] = ()

    def __call__(self, text: str) -> str:
        text = _CONTROL.sub("", _ANSI.sub("", text.replace("\r\n", "\n")))
        for secret in sorted(filter(None, self.secrets), key=len, reverse=True):
            if len(secret) >= 4:
                text = text.replace(secret, "***")
        for folder, shown in ((self.workspace, "."), *((f, "<path>") for f in self.folders)):
            # A root or a drive letter alone would match everything.
            if len(folder.strip("/\\")) > 2:
                for form in (folder, folder.replace("\\", "/"), folder.replace("\\", "\\\\")):
                    text = text.replace(form, shown)
        for pattern in _SECRETS:
            text = pattern.sub("***", text)
        text = _BEARER.sub(r"\1 ***", text)
        text = _ASSIGNED.sub(r"\1***", text)
        text = _URL.sub("<url>", text)
        text = _SCP.sub("<url>", text)
        text = _EMAIL.sub("<email>", text)
        text = _ADDRESS.sub("<address>", text)
        text = _WINDOWS_PATH.sub("<path>", text)
        return _POSIX_PATH.sub("<path>", text)


def defuse(text: str) -> str:
    """Break mentions and issue references, which also act from code blocks in commits."""
    text = text.replace("@", f"@{_ZWSP}").replace("#", f"#{_ZWSP}")
    return re.sub(r"(?i)\b(gh)-(?=\d)", rf"\1{_ZWSP}-", text)


def inline(text: str, redact: Redactor, limit: int = MAX_LINE_CHARS) -> str:
    """One line of someone else's text, as plain text inside Markdown."""
    text = " ".join(redact(text).split())
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    text = text.replace("&", "&amp;")
    # The placeholders above contain "<", so they are escaped here too.
    text = re.sub(r"([\\`*_\[\]|~])", r"\\\1", text)
    text = text.replace("<", "&lt;").replace(">", "&gt;")
    return defuse(text)


def block(text: str, redact: Redactor) -> str:
    """The end of some output, in a fence that nothing inside it can close."""
    text = redact(text).rstrip()
    lines = text.split("\n")
    cut = len(lines) > MAX_OUTPUT_LINES or len(text) > MAX_OUTPUT_CHARS
    text = defuse("\n".join(lines[-MAX_OUTPUT_LINES:])[-MAX_OUTPUT_CHARS:])
    if cut:
        text = f"[earlier output left out]\n{text}"
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{text or '(no output)'}\n{fence}"


@dataclass(frozen=True)
class Check:
    label: str
    command: str = ""
    # None: configured, but it never ran.
    passed: bool | None = None
    output: str | None = None


@dataclass(frozen=True)
class Review:
    verdict: str
    summary: str
    issues: tuple[str, ...] = ()
    # Decided by code (protected tests), with no model asked.
    automatic: bool = False
    usable: bool = True
    model: str = ""
    # None: not recorded.
    independent: bool | None = None


@dataclass(frozen=True)
class TaskEvidence:
    title: str
    status: str
    # None: the task has no run to take evidence from.
    run_status: str | None = None
    # None: not recorded, so it is unknown whether the project had checks.
    checks: tuple[Check, ...] | None = None
    review: Review | None = None
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Cost:
    input_tokens: int = 0
    output_tokens: int = 0
    # None: at least one part of it is not known.
    usd: float | None = None
    models: tuple[str, ...] = ()
    attempts: int = 0
    why_unknown: str = ""


@dataclass(frozen=True)
class Evidence:
    spec_title: str
    criteria: tuple[str, ...]
    tasks: tuple[TaskEvidence, ...]
    cost: Cost
    # How the pushed branch compares with what the checks and the review saw.
    match: str
    spec_link: str = ""
    spec_note: str = ""
    follows: str = ""
    notes: tuple[str, ...] = field(default_factory=tuple)


def title_for(subject: str, redact: Redactor) -> str:
    text = " ".join(redact(subject).split())[:MAX_TITLE_CHARS]
    return defuse(text) or "Work from AgentForge"


def render(evidence: Evidence, redact: Redactor) -> str:
    """The whole body. Output blocks are dropped first if it would be too long."""
    body = _render(evidence, redact, outputs=True)
    if len(body) > MAX_BODY_CHARS:
        body = _render(evidence, redact, outputs=False)
    if len(body) > MAX_BODY_CHARS:
        note = "\n\n**This description was cut to fit. The rest is in AgentForge.**\n"
        body = body[: MAX_BODY_CHARS - len(note)].rsplit("\n", 1)[0] + note
    return body


def _render(evidence: Evidence, redact: Redactor, *, outputs: bool) -> str:
    done = sum(task.status == "done" for task in evidence.tasks)
    newest = _newest(evidence.tasks)
    lines = [
        "_Written by AgentForge from what it recorded, not by a model._",
        "",
        "## At a glance",
        "",
        f"- Tasks: {done} of {len(evidence.tasks)} done",
        f"- Checks: {_checks_summary(newest)}",
        f"- Review: {_review_summary(evidence.tasks)}",
        f"- Branch: {evidence.match}",
        f"- Cost: {_cost_summary(evidence.cost)}",
    ]
    if evidence.follows:
        lines.append(f"- Follows an earlier pull request: {evidence.follows}")
    lines += [f"- {note}" for note in evidence.notes]
    lines += ["", "## Specification", "", f"**{inline(evidence.spec_title, redact)}**"]
    if evidence.spec_link:
        lines += ["", f"[The specification file]({evidence.spec_link})"]
    if evidence.spec_note:
        lines += ["", evidence.spec_note]
    lines += ["", "Acceptance criteria:", ""]
    lines += [f"- {inline(c, redact)}" for c in evidence.criteria[:MAX_CRITERIA]] or [
        "- None recorded."
    ]
    if len(evidence.criteria) > MAX_CRITERIA:
        lines.append(f"- …and {len(evidence.criteria) - MAX_CRITERIA} more.")
    lines += ["", "## Tasks"]
    for task in evidence.tasks[:MAX_TASKS]:
        lines += _task(task, redact, outputs=outputs and task is newest)
    if len(evidence.tasks) > MAX_TASKS:
        lines += ["", f"…and {len(evidence.tasks) - MAX_TASKS} more tasks."]
    lines += ["", "## Cost", "", f"- {_cost_summary(evidence.cost)}"]
    cost = evidence.cost
    lines.append(f"- Tokens: {cost.input_tokens:,} in, {cost.output_tokens:,} out")
    lines.append(f"- Runs counted: {cost.attempts}")
    if cost.models:
        lines.append(f"- Models: {', '.join(inline(m, redact, 100) for m in cost.models)}")
    lines.append(
        "- Not included: writing the specification, and follow-up runs started outside a task."
    )
    return "\n".join(lines) + "\n"


def _newest(tasks: Iterable[TaskEvidence]) -> TaskEvidence | None:
    """The task whose run is the latest; callers list tasks oldest run first."""
    ran = [task for task in tasks if task.run_status is not None]
    return ran[-1] if ran else None


def _task(task: TaskEvidence, redact: Redactor, *, outputs: bool) -> list[str]:
    lines = ["", f"### {inline(task.title, redact, 200)}", ""]
    if task.status != "done":
        lines.append("- **Not done yet.**")
    if task.run_status is None:
        if task.status == "done":
            lines.append("- Marked done by hand: not checked, not reviewed.")
        return lines
    if task.run_status != "completed":
        lines.append(f"- Its last run did not complete (it is {task.run_status}).")
    if task.checks is None:
        lines.append("- Checks: not recorded.")
    elif not task.checks:
        lines.append("- Checks: no checks configured.")
    for check in task.checks or ():
        state = {True: "passed", False: "**FAILED**", None: "configured but did not run"}
        command = f" ({inline(check.command, redact, 200)})" if check.command else ""
        lines.append(f"- {inline(check.label, redact, 40)}: {state[check.passed]}{command}")
    lines += _review(task.review, redact)
    lines += [f"- Note: {inline(note, redact)}" for note in task.notes[-MAX_NOTES:]]
    if outputs:
        for check in task.checks or ():
            if check.output is not None:
                label = inline(check.label, redact, 40)
                lines += ["", f"<details><summary>Output of the {label} check</summary>", ""]
                lines += [block(check.output, redact), "", "</details>"]
    return lines


def _review(review: Review | None, redact: Redactor) -> list[str]:
    if review is None:
        return ["- Review: not reviewed."]
    if not review.usable:
        return ["- Review: not reviewed (the reviewer's reply could not be read)."]
    if review.automatic:
        lines = ["- Review: **rejected** automatically, by a rule and not by a model."]
    else:
        verdict = "approved" if review.verdict == "approve" else "**asked for changes**"
        by = f" by {inline(review.model, redact, 100)}" if review.model else ""
        independent = {
            True: "a different model from the one that did the work",
            False: "**the same model that did the work**",
            None: "not recorded whether it was a different model",
        }[review.independent]
        lines = [f"- Review: {verdict}{by} ({independent})."]
    if review.summary:
        lines.append(f"  - Summary: {inline(review.summary, redact)}")
    lines += [f"  - Issue: {inline(issue, redact)}" for issue in review.issues[:MAX_ISSUES]]
    if len(review.issues) > MAX_ISSUES:
        lines.append(f"  - …and {len(review.issues) - MAX_ISSUES} more issues.")
    return lines


def _checks_summary(task: TaskEvidence | None) -> str:
    if task is None or task.checks is None:
        return "not recorded"
    if not task.checks:
        return "no checks configured"
    if any(check.passed is False for check in task.checks):
        return "**a check failed**"
    if any(check.passed is None for check in task.checks):
        return "**not all configured checks ran**"
    return "passed in the latest run"


def _review_summary(tasks: tuple[TaskEvidence, ...]) -> str:
    done = [task for task in tasks if task.status == "done"]
    reviews = [task.review for task in done if task.review is not None and task.review.usable]
    if not reviews:
        return "not reviewed"
    approved = sum(review.verdict == "approve" for review in reviews)
    text = f"{approved} of {len(done)} done tasks approved"
    if len(reviews) < len(done):
        text += f", **{len(done) - len(reviews)} not reviewed**"
    if any(review.independent is not True for review in reviews):
        text += " (not always by a different model)"
    return text


def _cost_summary(cost: Cost) -> str:
    if cost.usd is None:
        why = f" ({cost.why_unknown})" if cost.why_unknown else ""
        return f"cost unknown{why}"
    return f"about ${cost.usd:.4f}, estimated from the configured prices"
